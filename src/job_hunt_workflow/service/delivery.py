import pathlib

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage, ChatOptions
from job_hunt_workflow.schemas import Conversation, EventLog


class BossDeliveryService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        limit: int,
        options: ChatOptions,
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
            return await self._run(page, limit, options, event_type)

    async def _run(
        self, page: Page, limit: int, options: ChatOptions, event_type: str
    ) -> EventLog:
        targets = self.repositories.jobs.pending_delivery(limit, "boss")
        event_log: EventLog | None = None
        async for item in BossPage(page).chat(event_type, targets, options):
            if isinstance(item, Conversation):
                self.repositories.conversations.save(item)
                self.repositories.jobs.mark_action(
                    item.platform, item.job_id, item.status
                )
                continue

            event_log = item
            self.repositories.events.save(item)

        if event_log is None:
            raise RuntimeError("打招呼未产生 EventLog")
        return event_log
