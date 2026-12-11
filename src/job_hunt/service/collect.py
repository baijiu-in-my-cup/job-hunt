import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt.browser_manager import BrowserManager
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.platforms import CollectOptions
from job_hunt.platforms.manager import PlatformsManager
from job_hunt.schemas import PlatformEnum, Trace


class CollectService:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def run(
        self,
        *,
        platform: PlatformEnum,
        storage_state: pathlib.Path,
        cdp_endpoint_url: str,
        options: CollectOptions,
    ) -> Trace:
        trace = Trace(
            domain=f"collect.{platform.value}",
            started_at=datetime.now(),
            data={"options": options.model_dump()},
        )
        with self.database.session() as db_session:
            Repositories(db_session).traces.save(trace)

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
                trace.data.update(await self._run(platform, page, options))
        except BaseException as exc:
            trace.end(exc)
            with self.database.session() as db_session:
                Repositories(db_session).traces.save(trace)
            raise

        trace.end()
        with self.database.session() as db_session:
            Repositories(db_session).traces.save(trace)
        return trace

    async def _run(
        self, platform: PlatformEnum, page: Page, options: CollectOptions
    ) -> dict[str, int]:
        results: list[str] = []
        # AI: 整次采集共用一个事务；中途失败整批不落库，采集幂等，重跑即可
        with self.database.session() as db_session:
            repositories = Repositories(db_session)
            # AI: 平台决定采集实现，options 由调用方按平台构造，门面内部断言类型
            async for job in PlatformsManager(page)[platform].collect(options):
                results.append(repositories.jobs.upsert(job))
        return {
            "collected_count": len(results),
            "new_count": results.count("new"),
            "updated_count": results.count("updated"),
        }
