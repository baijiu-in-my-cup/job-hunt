import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage, ChatOptions
from job_hunt_workflow.schemas import EventLog


class BossDeliveryService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        limit: int,
        options: ChatOptions,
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
            return await self._run(page, limit, options)

    async def _run(self, page: Page, limit: int, options: ChatOptions) -> EventLog:
        targets = self.repositories.jobs.pending_delivery(limit, "boss")
        # AI: 运行记录由 service 产出并落库，平台层只回吐会话
        event_log = EventLog(
            event_type="boss.deliver",
            started_at=datetime.now(),
            data={"target_count": len(targets)},
        )
        self.repositories.events.save(event_log)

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
        except BaseException as exc:
            # AI: 补完记录再原样抛出，避免库里只剩 finished_at 为空的半成品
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
