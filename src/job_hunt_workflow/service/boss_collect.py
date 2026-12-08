import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage
from job_hunt_workflow.platforms.boss.collect import CollectOptions
from job_hunt_workflow.schemas import EventLog


class BossCollectService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        options: CollectOptions,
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
            return await self._run(page, options)

    async def _run(self, page: Page, options: CollectOptions) -> EventLog:
        # AI: 运行记录由 service 产出并落库，平台层只回吐岗位；event_type 与平台绑定，
        # 所以写在这里而不是 BossPage
        event_log = EventLog(
            event_type="boss.collect",
            started_at=datetime.now(),
            data={"options": options.model_dump()},
        )
        self.repositories.events.save(event_log)

        counts = {"collected_count": 0, "new_count": 0, "updated_count": 0}
        try:
            async for job in BossPage(page).collect(options):
                result = self.repositories.jobs.upsert(job)
                counts["collected_count"] += 1
                counts["new_count" if result == "new" else "updated_count"] += 1
        except BaseException as exc:
            # AI: 中断和普通异常都要把已落库的 started 记录补完整，否则库里只剩一条
            # AI: finished_at 为空的半成品，与"进程仍在运行"无法区分。补完原样抛出
            name = type(exc).__name__
            event_log.finished_at = datetime.now()
            # AI: KeyboardInterrupt/CancelledError 的 str() 为空，只留类型名
            event_log.error = f"{name}: {exc}" if str(exc) else name
            event_log.data.update(counts)
            self.repositories.events.save(event_log)
            raise

        event_log.finished_at = datetime.now()
        event_log.data.update(counts)
        self.repositories.events.save(event_log)
        return event_log
