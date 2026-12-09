import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage
from job_hunt_workflow.platforms.boss.collect import CollectOptions
from job_hunt_workflow.schemas import Trace


class BossCollectService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        storage_state: pathlib.Path,
        cdp_endpoint_url: str,
        options: CollectOptions,
    ) -> Trace:
        trace = Trace(
            domain="boss.collect",
            started_at=datetime.now(),
            data={"options": options.model_dump()},
        )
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
                trace.data.update(await self._run(page, options))
        except BaseException as exc:
            trace.end(exc)
            self.repositories.traces.save(trace)
            raise

        trace.end()
        self.repositories.traces.save(trace)
        return trace

    async def _run(self, page: Page, options: CollectOptions) -> dict[str, int]:
        data = {"collected_count": 0, "new_count": 0, "updated_count": 0}
        async for job in BossPage(page).collect(options):
            result = self.repositories.jobs.upsert(job)
            data["collected_count"] += 1
            data["new_count" if result == "new" else "updated_count"] += 1
        return data
