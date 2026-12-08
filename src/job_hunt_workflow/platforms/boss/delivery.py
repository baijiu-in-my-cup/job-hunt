from datetime import datetime

from rebrowser_playwright.async_api import Locator, Page, Response
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt_workflow.schemas import (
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
    # AI: 页面稳定等待作为构造入参，避免模块级常量；默认 3 秒覆盖 DOM 渲染
    def __init__(self, page: Page, settle_ms: int = 3_000) -> None:
        self.page = page
        self.settle_ms = settle_ms

    async def _send(
        self,
        area_locator: Locator,
        send_locator: Locator,
        echo_locator: Locator,
        message: str,
    ) -> None:
        # AI: 逐字输入模拟真人，delay 30ms 接近正常打字速度，避免整段话术耗时过长
        await area_locator.type(message, delay=30)
        # AI: 发送按钮未输入时 class 含 disabled，用断言表达前置条件
        await pw_expect(send_locator).to_be_enabled()
        await send_locator.click()
        await self.page.wait_for_timeout(self.settle_ms)
        # AI: 回显确认话术真正进入会话；不加非空断言，BOSS 容器本就有系统文案，非空证明不了发送成功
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
        # AI: 点击即发起 getBossData 和 historyMsg，两个 expect_response 包住，替代常驻监听+队列
        async with (
            self.page.expect_response(self._is_boss_data, timeout=10_000) as boss_info,
            self.page.expect_response(self._is_history, timeout=10_000) as history_info,
        ):
            await continue_locator.click()
            await self.page.wait_for_url("**/web/geek/chat**", timeout=15_000)
        boss_body = await (await boss_info.value).json()
        actual = boss_body["zpData"]["data"]["encryptJobId"]
        messages = self._parse_messages(await (await history_info.value).json())
        return actual, messages

    async def perform(self, target: DeliveryTarget) -> ChatResult:
        message = target.greeting_message.strip()
        if not message:
            raise ActionFailure("failed", "缺少招呼话术，请先运行 eval apply")
        await self.page.goto(target.job_url, wait_until="domcontentloaded")
        await self.page.wait_for_timeout(self.settle_ms)

        # AI: 两种入口精确分流，避免正则一次命中导致的模糊定位
        start_locator = self.page.get_by_role("link", name="立即沟通", exact=True)
        continue_locator = self.page.get_by_role("link", name="继续沟通", exact=True)
        entry_locator = continue_locator.or_(start_locator)
        try:
            await pw_expect(entry_locator).to_be_visible(timeout=self.settle_ms)
        except AssertionError as exc:
            raise ActionFailure(
                "failed", "未找到「立即沟通」或「继续沟通」入口"
            ) from exc
        # AI: 已等到入口可见，两入口互斥，此时 DOM 计数判断分支没有时序竞态
        if await continue_locator.count():
            return await self._perform_existing(
                message=message, target=target, continue_locator=continue_locator
            )
        return await self._perform_new(message=message, start_locator=start_locator)

    async def _perform_new(self, message: str, start_locator: Locator) -> ChatResult:
        # AI: 首次弹描述框不跳转，不发 historyMsg；发出的话术作为唯一一条消息
        await start_locator.click()
        await self.page.wait_for_timeout(self.settle_ms)
        modal_input_locator = self.page.get_by_placeholder("请简短描述您的问题")
        # AI: 带超时的断言替代瞬时 is_visible，等待弹框渲染完成
        await pw_expect(modal_input_locator).to_be_visible(timeout=self.settle_ms)
        # AI: 弹框发送控件无 button role，沿用 v0 已验证的 .send-message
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

    async def _perform_existing(
        self, message: str, target: DeliveryTarget, continue_locator: Locator
    ) -> ChatResult:
        actual, messages = await self._click_continue(continue_locator)
        # AI: 先按 job_id 精确校验，同名公司/职位也能区分
        if actual != target.job_id:
            raise ActionFailure(
                "failed",
                f"聊天页岗位与目标不符：期望 {target.job_id}，实际 {actual}",
            )
        # AI: #chat-input 是 contenteditable div，ARIA 无精确 name，用 id 唯一定位
        chat_input_locator = self.page.locator("#chat-input")
        # AI: .chat-conversation 是当前会话消息区，比 .chat-container 更贴近对话内容
        conversation_locator = self.page.locator(".chat-conversation")
        # AI: 用结构化消息判断话术是否已发过，避免读 DOM 文本并截断匹配
        if any(item.sender == "me" and item.content == message for item in messages):
            return ChatResult(status="already_done", messages=messages)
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
