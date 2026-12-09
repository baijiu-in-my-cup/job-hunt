from datetime import datetime

from loguru import logger
from rebrowser_playwright.async_api import Locator, Page, Response
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt.schemas import (
    ActionStatus,
    ChatMessage,
    ChatResult,
    DeliveryTarget,
)

from .raw_schemas import BossChatHistoryResponse, BossChatTextMessage


class ActionFailure(Exception):
    # AI: 失败态由异常承载，status 供落库与编排层停批；成功路径不靠异常返回
    def __init__(self, status: ActionStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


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

    async def run(self) -> ChatResult:
        # AI: 失败一律收成 ChatResult；只兜 Exception，吞掉 CancelledError 会让 Ctrl+C 失效
        try:
            return await self._run()
        except ActionFailure as exc:
            # AI: 断言失败带整段 call log，截断避免污染 conversations.error
            return ChatResult(status=exc.status, messages=[], error=str(exc)[:300])
        except Exception as exc:
            # AI: 平台 DOM 异常统一落为 failed，避免单个岗位异常中断整批
            logger.exception("单个岗位打招呼出现异常")
            return ChatResult(status="failed", messages=[], error=str(exc)[:300])

    async def _run(self) -> ChatResult:
        message = self.target.pending_message.strip()
        if not message:
            raise ActionFailure("failed", "缺少待发话术，请先运行 eval-apply")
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
        return await self._greet_from_modal(message=message, start_locator=start_locator)

    async def _greet_from_modal(self, message: str, start_locator: Locator) -> ChatResult:
        # AI: 首次弹描述框不跳转，不发 historyMsg；发出的话术作为唯一一条消息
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
        return ChatResult(
            status="succeeded",
            messages=[
                ChatMessage(sender="me", content=message, created_at=datetime.now())
            ],
        )

    async def _greet_from_thread(
        self, message: str, continue_locator: Locator
    ) -> ChatResult:
        actual, messages = await self._click_continue(continue_locator)
        # AI: 先按 job_id 精确校验，同名公司/职位也能区分
        if actual != self.target.job_id:
            raise ActionFailure(
                "failed",
                f"聊天页岗位与目标不符：期望 {self.target.job_id}，实际 {actual}",
            )
        # AI: 会话非空就不再插话，人类已主动沟通过时 AI 必须退出
        if messages:
            if any(item.sender == "me" and item.content == message for item in messages):
                return ChatResult(status="succeeded", messages=messages)
            status: ActionStatus = (
                "created_by_hr" if messages[0].sender == "hr" else "created_by_human"
            )
            return ChatResult(status=status, messages=messages)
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
        messages.append(
            ChatMessage(sender="me", content=message, created_at=datetime.now())
        )
        return ChatResult(status="succeeded", messages=messages)
