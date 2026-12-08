import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage, ChatOptions
from job_hunt_workflow.schemas import Trace


class BossDeliveryService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        limit: int,
        options: ChatOptions,
    ) -> Trace:
        trace = Trace(domain="boss.deliver", started_at=datetime.now())
        self.repositories.traces.save(trace)

        try:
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
                trace.data.update(await self._run(page, limit, options))
        except BaseException as exc:
            trace.end(exc)
            self.repositories.traces.save(trace)
            raise

        trace.end()
        self.repositories.traces.save(trace)
        return trace

    async def _run(
        self, page: Page, limit: int, options: ChatOptions
    ) -> dict[str, int]:
        targets = self.repositories.jobs.pending_delivery(limit, "boss")
        data = {"target_count": len(targets), "greeted": 0, "failed": 0}
        async for conversation in BossPage(page).chat(targets, options):
            self.repositories.conversations.save(conversation)
            self.repositories.jobs.mark_action(
                conversation.platform, conversation.job_id, conversation.status
            )
            data[conversation.status] += 1
        return data
