import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt.browser_manager import BrowserManager
from job_hunt.database.repositories import Repositories
from job_hunt.platforms.boss import BossPage, ChatOptions
from job_hunt.schemas import ChatMessage, Trace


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
        targets = self.repositories.jobs.pending_delivery(limit, "boss")
        conversations = {
            conversation.job_id: conversation
            for conversation in self.repositories.conversations.pending(limit, "boss")
        }
        statuses: list[str] = []
        failures: list[dict[str, str]] = []
        async for observation in BossPage(page).chat(targets, options):
            conversation = conversations[observation.job_id]
            # AI: 平台层只报事实，状态与发起方在这里解释；created_at 与 retry_count 不动
            conversation.messages = [
                ChatMessage(
                    sender=item.sender, content=item.content, created_at=item.sent_at
                )
                for item in observation.messages
            ]
            conversation.error = observation.error
            conversation.updated_at = datetime.now()
            if observation.error is not None:
                # AI: 失败不改变发起方，仍按 AI 待发计，待发话术留给下次重试
                conversation.status = "pending"
                conversation.initiator = "ai"
            else:
                pending = conversation.pending_message.strip()
                # AI: 待发话术已在会话里，说明上次发成功但没落库，不再重复发送
                echoed = any(
                    item.sender == "me" and item.content.strip() == pending
                    for item in conversation.messages
                )
                conversation.status = (
                    "sent" if observation.sent or echoed else "pending"
                )
                # AI: 发起方看 AI 开口之前有没有人，自己发的那条不算
                prior = [
                    item
                    for item in conversation.messages
                    if not (item.sender == "me" and item.content.strip() == pending)
                ]
                conversation.initiator = (
                    "ai"
                    if not prior
                    else ("hr" if prior[0].sender == "hr" else "human")
                )
                # AI: 发出去了或轮不到 AI 时，待发话术不该留着
                if conversation.status == "sent" or conversation.initiator != "ai":
                    conversation.pending_message = ""
            self.repositories.conversations.save(conversation)
            statuses.append(conversation.status)
            # AI: 单岗位失败原因只留最后一次在会话上，历史靠 trace 留存
            error = conversation.error
            if conversation.status == "pending" and error is not None:
                failures.append({"job_id": conversation.job_id, "error": error})
        return {
            "target_count": len(targets),
            "sent": statuses.count("sent"),
            "pending": statuses.count("pending"),
            "failures": failures,
        }
