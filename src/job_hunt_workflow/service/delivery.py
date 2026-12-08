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
        # AI: 运行记录覆盖整个 run，浏览器启动失败也要留下记录
        trace = Trace(domain="boss.deliver", started_at=datetime.now())
        self.repositories.traces.save(trace)

        # AI: 浏览器生命周期属于 service，CLI 只负责展示 Trace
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
                await self._run(page, limit, options, trace.data)
        except BaseException as exc:
            # AI: 补完记录再原样抛出，避免库里只剩 ended_at 为空的半成品
            trace.end(exc)
            self.repositories.traces.save(trace)
            raise

        trace.end()
        self.repositories.traces.save(trace)
        return trace

    async def _run(
        self,
        page: Page,
        limit: int,
        options: ChatOptions,
        data: dict[str, object],
    ) -> None:
        # AI: 只接收 trace.data 而不是 Trace——业务循环只需要一个写计数的地方
        targets = self.repositories.jobs.pending_delivery(limit, "boss")
        data["target_count"] = len(targets)

        # AI: 计数取自 action_status 而非 status——status 把 succeeded 与 already_done
        # 都压成 greeted，从它反推会丢掉"本次是否真的发出"
        counts: dict[str, int] = {"succeeded": 0, "already_done": 0, "failed": 0}
        try:
            async for conversation in BossPage(page).chat(targets, options):
                self.repositories.conversations.save(conversation)
                self.repositories.jobs.mark_action(
                    conversation.platform, conversation.job_id, conversation.status
                )
                counts[conversation.action_status] += 1
        finally:
            # AI: 计数在成功与失败时都要留下，异常继续向上抛给 run 收尾
            data.update(counts)
