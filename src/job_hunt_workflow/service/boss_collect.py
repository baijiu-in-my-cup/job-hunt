import asyncio
import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage
from job_hunt_workflow.platforms.boss.collect import CollectOptions
from job_hunt_workflow.schemas import EventLog, JobPosting


class BossCollectService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        options: CollectOptions,
        event_type: str,
    ) -> EventLog:
        # AI: 浏览器生命周期属于 service，CLI 只负责展示 EventLog
        async with (
            BrowserManager() as manager,
            manager.new_browser_context(
                storage_state=browser_storage_state
            ) as browser_context,
        ):
            page = (
                browser_context.pages[0]
                if browser_context.pages
                else await browser_context.new_page()
            )
            return await self._run(page, options, event_type)

    async def _run(
        self, page: Page, options: CollectOptions, event_type: str
    ) -> EventLog:
        collected_count = 0
        new_count = 0
        updated_count = 0
        event_log: EventLog | None = None

        try:
            async for item in BossPage(page).collect(event_type, options):
                if isinstance(item, JobPosting):
                    result = self.repositories.jobs.upsert(item)
                    collected_count += 1
                    if result == "new":
                        new_count += 1
                    else:
                        updated_count += 1
                    continue

                event_log = item
                if item.finished_at is not None:
                    item.data.update(
                        collected_count=collected_count,
                        new_count=new_count,
                        updated_count=updated_count,
                    )
                self.repositories.events.save(item)
        except (KeyboardInterrupt, asyncio.CancelledError) as exc:
            # AI: 中断时把已落库的 started 记录补成完整记录，避免留下无原因的半条 EventLog
            if event_log is not None:
                event_log.finished_at = datetime.now()
                event_log.error = f"运行被中断：{type(exc).__name__}"
                event_log.data.update(
                    collected_count=collected_count,
                    new_count=new_count,
                    updated_count=updated_count,
                )
                self.repositories.events.save(event_log)
            raise

        if event_log is None:
            raise RuntimeError("采集未产生 EventLog")
        return event_log
