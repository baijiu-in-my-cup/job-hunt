from datetime import datetime

from loguru import logger
from rebrowser_playwright.async_api import Locator, Page, Response
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt.schemas import BossChatSnapshot, ChatMessage, DeliveryTarget

from .raw_schemas import BossChatHistoryResponse, BossChatTextMessage


class ActionFailure(Exception):
    # AI: 失败由异常承载，run 统一收成 BossChatSnapshot.error；成功路径不靠异常返回
    pass


class ChatWorker:
    def __init__(self, page: Page, target: DeliveryTarget) -> None:
        self.page = page
        self.target = target

    async def _send(
        self,
        area_locator: Locator,
        send_locator: Locator,
        echo_locator: Locator,
        message: str,
    ) -> None:
        await area_locator.type(message, delay=30)
        await pw_expect(send_locator).to_be_enabled()
        await send_locator.click()
        # AI: 回显确认话术进入会话；容器本就有系统文案，非空证明不了发送成功
        await pw_expect(echo_locator).to_contain_text(message[:15])

    @staticmethod
    def _is_boss_data(response: Response) -> bool:
        # AI: getBossData 是 chat 页加载当前会话时发起的请求，响应含 encryptJobId
        return "getBossData" in response.url and response.ok

    @staticmethod
    def _is_history(response: Response) -> bool:
        # AI: historyMsg 返回当前会话的结构化消息，received 区分收发方向
        return "historyMsg" in response.url and response.ok

    @staticmethod
    def _parse_messages(payload: object) -> list[ChatMessage]:
        # AI: 响应结构交给 Pydantic 严格校验，结构异常显式抛出，不静默返回空
        history = BossChatHistoryResponse.model_validate(payload)
        messages: list[ChatMessage] = []
        for item in history.zp_data.messages:
            # AI: 只取文本消息；type=3/4 是职位卡片与系统推广，不是对话内容
            if item.get("type") != 1:
                continue
            text = BossChatTextMessage.model_validate(item)
            if not text.body.content.strip():
                continue
            messages.append(
                ChatMessage(
                    sender="hr" if text.received else "me",
                    content=text.body.content,
                    created_at=datetime.fromtimestamp(text.time / 1000),
                )
            )
        return messages

    async def _click_continue(
        self, continue_locator: Locator
    ) -> tuple[str, list[ChatMessage]]:
        # AI: 点击即发起 getBossData 与 historyMsg，用 expect_response 包住触发动作
        async with (
            self.page.expect_response(self._is_boss_data) as boss_info,
            self.page.expect_response(self._is_history) as history_info,
        ):
            await continue_locator.click()
            await self.page.wait_for_url("**/web/geek/chat**")
        boss_body = await (await boss_info.value).json()
        actual = boss_body["zpData"]["data"]["encryptJobId"]
        messages = self._parse_messages(await (await history_info.value).json())
        return actual, messages

    async def run(self) -> BossChatSnapshot:
        # AI: 失败也产一份完整结论，error 非空；调用方不必区分异常与正常返回
        try:
            return await self._run()
        except Exception as exc:
            # AI: 断言失败自带整段 call log，再打一次堆栈只会淹没真正原因
            if not isinstance(exc, ActionFailure):
                logger.exception("单个岗位打招呼出现异常")
            # AI: 失败原因保证非空，None 才表示无失败；空描述用异常类名兜底
            return BossChatSnapshot(
                job_id=self.target.job_id,
                status="pending",
                initiator="ai",
                error=(str(exc).strip() or type(exc).__name__)[:300],
            )

    async def _run(self) -> BossChatSnapshot:
        message = self.target.pending_message.strip()
        if not message:
            raise ActionFailure("缺少待发话术，请先运行 eval-apply")
        await self.page.goto(self.target.job_url, wait_until="domcontentloaded")

        # AI: 两种入口精确分流，避免正则一次命中导致的模糊定位
        start_locator = self.page.get_by_role("link", name="立即沟通", exact=True)
        continue_locator = self.page.get_by_role("link", name="继续沟通", exact=True)
        await pw_expect(continue_locator.or_(start_locator)).to_be_visible()
        # AI: 用 count 判存在而非 is_visible：未渲染时 click 会等可见，is_visible 的分流结论无法补救
        if await continue_locator.count():
            return await self._greet_from_thread(
                message=message, continue_locator=continue_locator
            )
        return await self._greet_from_modal(
            message=message, start_locator=start_locator
        )

    async def _greet_from_modal(
        self, message: str, start_locator: Locator
    ) -> BossChatSnapshot:
        # AI: 首次弹描述框不跳转，不发 historyMsg，拿不到既有会话
        await start_locator.click()
        modal_input_locator = self.page.get_by_placeholder("请简短描述您的问题")
        # AI: 带超时的断言替代瞬时 is_visible，等待弹框渲染完成
        await pw_expect(modal_input_locator).to_be_visible()
        # AI: 弹框发送控件无 button role，只能用 class 定位
        await self._send(
            area_locator=modal_input_locator,
            send_locator=self.page.locator(".send-message"),
            echo_locator=self.page.locator(".message-list"),
            message=message,
        )
        return BossChatSnapshot(
            job_id=self.target.job_id,
            status="sent",
            initiator="ai",
            messages=[
                ChatMessage(sender="me", content=message, created_at=datetime.now())
            ],
        )

    async def _greet_from_thread(
        self, message: str, continue_locator: Locator
    ) -> BossChatSnapshot:
        actual, messages = await self._click_continue(continue_locator)
        # AI: 先按 job_id 精确校验，同名公司/职位也能区分
        if actual != self.target.job_id:
            raise ActionFailure(
                f"聊天页岗位与目标不符：期望 {self.target.job_id}，实际 {actual}"
            )
        # AI: 会话非空就不发；从历史生成快照时顺手判完发起方与是否已发
        if messages:
            return BossChatSnapshot.from_history(
                job_id=self.target.job_id, messages=messages, greeting=message
            )
        # AI: #chat-input 是 contenteditable div，ARIA 无精确 name，用 id 唯一定位
        chat_input_locator = self.page.locator("#chat-input")
        # AI: .chat-conversation 是当前会话消息区，比 .chat-container 更贴近对话内容
        conversation_locator = self.page.locator(".chat-conversation")
        await self._send(
            area_locator=chat_input_locator,
            send_locator=self.page.get_by_role("button", name="发送"),
            echo_locator=conversation_locator,
            message=message,
        )
        return BossChatSnapshot(
            job_id=self.target.job_id,
            status="sent",
            initiator="ai",
            messages=[
                ChatMessage(sender="me", content=message, created_at=datetime.now())
            ],
        )
