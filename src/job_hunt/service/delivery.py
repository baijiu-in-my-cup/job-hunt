import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt.browser_manager import BrowserManager
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.platforms.boss import BossPage, ChatOptions
from job_hunt.schemas import DeliveryTarget, PlatformEnum, Trace


class BossDeliveryService:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def run(
        self,
        storage_state: pathlib.Path,
        cdp_endpoint_url: str,
        limit: int,
        options: ChatOptions,
    ) -> Trace:
        trace = Trace(domain="deliver.boss", started_at=datetime.now())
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
                trace.data.update(await self._run(page, limit, options))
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
        self, page: Page, limit: int, options: ChatOptions
    ) -> dict[str, object]:
        with self.database.session() as db_session:
            repositories = Repositories(db_session)
            conversations = repositories.conversations.to_deliver(
                limit, PlatformEnum.BOSS
            )
            jobs = {
                job.job_id: job
                for job in repositories.jobs.get_jobs(
                    platform=PlatformEnum.BOSS,
                    job_ids=[item.job_id for item in conversations],
                )
            }
        # AI: 队列由会话决定，岗位只补打开页面需要的 url / 标题 / 公司名
        targets = [
            DeliveryTarget(
                platform=conversation.platform,
                job_id=conversation.job_id,
                job_url=job.job_url,
                title=job.title,
                company_name=job.company_name,
                pending_message=conversation.pending_message,
            )
            for conversation in conversations
            if (job := jobs.get(conversation.job_id)) is not None
            and job.job_url is not None
        ]
        statuses: list[str] = []
        failures: list[dict[str, str]] = []
        async for snapshot in BossPage(page).chat(targets, options):
            # AI: 每个岗位单独提交，页面上已完成的那条不会因后续失败回滚
            with self.database.session() as db_session:
                Repositories(db_session).conversations.save(PlatformEnum.BOSS, snapshot)
            statuses.append(snapshot.status)
            # AI: 单岗位失败原因只留最后一次在会话上，历史靠 trace 留存
            if snapshot.error is not None:
                failures.append({"job_id": snapshot.job_id, "error": snapshot.error})
        return {
            "target_count": len(targets),
            "sent": statuses.count("sent"),
            "not_sent": statuses.count("pending"),
            "failures": failures,
        }
