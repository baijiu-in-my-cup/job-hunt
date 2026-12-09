import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt.browser_manager import BrowserManager
from job_hunt.database.repositories import Repositories
from job_hunt.platforms.boss import BossPage, ChatOptions
from job_hunt.schemas import Trace


class BossDeliveryService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        storage_state: pathlib.Path,
        cdp_endpoint_url: str,
        limit: int,
        options: ChatOptions,
    ) -> Trace:
        trace = Trace(domain="boss.deliver", started_at=datetime.now())
        self.repositories.traces.save(trace)

        try:
            async with (
                BrowserManager(cdp_endpoint_url=cdp_endpoint_url) as manager,
                manager.new_browser_context(
                    storage_state=storage_state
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
        statuses: list[str] = []
        async for conversation in BossPage(page).chat(targets, options):
            self.repositories.conversations.save(conversation)
            statuses.append(conversation.status)
        return {
            "target_count": len(targets),
            "greeted": statuses.count("greeted"),
            "taken_over": statuses.count("taken_over"),
            "failed": statuses.count("failed"),
        }
