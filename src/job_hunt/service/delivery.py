import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt.browser_manager import BrowserManager
from job_hunt.database.repositories import Repositories
from job_hunt.platforms.boss import BossPage, ChatOptions
from job_hunt.schemas import DeliveryTarget, Trace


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
    ) -> dict[str, object]:
        conversations = self.repositories.conversations.pending(limit, "boss")
        jobs = {
            job.job_id: job
            for job in self.repositories.jobs.get_jobs(
                platform="boss", job_ids=[item.job_id for item in conversations]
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
        ]
        statuses: list[str] = []
        failures: list[dict[str, str]] = []
        async for snapshot in BossPage(page).chat(targets, options):
            self.repositories.conversations.save("boss", snapshot)
            statuses.append(snapshot.status)
            # AI: 单岗位失败原因只留最后一次在会话上，历史靠 trace 留存
            if snapshot.error is not None:
                failures.append({"job_id": snapshot.job_id, "error": snapshot.error})
        return {
            "target_count": len(targets),
            "sent": statuses.count("sent"),
            "pending": statuses.count("pending"),
            "failures": failures,
        }
