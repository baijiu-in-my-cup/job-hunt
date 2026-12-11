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
        # AI: locator 是查询描述符而非元素引用，页面重载后仍指向新页面，构造时建一次即可
        self._start_locator = page.get_by_role("link", name="立即沟通", exact=True)
        self._continue_locator = page.get_by_role("link", name="继续沟通", exact=True)

    async def _send(
        self, *, area_locator: Locator, send_locator: Locator, message: str
    ) -> None:
        # AI: 只负责投递；是否发出由会话历史判定，前端回显证明不了发送成功
        await area_locator.type(message, delay=30)
        await pw_expect(send_locator).to_be_enabled()
        await send_locator.click()

    @staticmethod
    def _is_boss_data(response: Response) -> bool:
        # AI: getBossData 是 chat 页加载当前会话时发起的请求，响应含 encryptJobId
        return "getBossData" in response.url and response.ok

    @staticmethod
    def _is_history(response: Response) -> bool:
        # AI: historyMsg 返回当前会话的结构化消息，received 区分收发方向
        return "historyMsg" in response.url and response.ok

    @staticmethod
    def _parse_messages(payload: object, *, boss_uid: int) -> list[ChatMessage]:
        # AI: 响应结构交给 Pydantic 严格校验，结构异常显式抛出，不静默返回空
        history = BossChatHistoryResponse.model_validate(payload)
        messages: list[ChatMessage] = []
        for item in history.zp_data.messages:
            # AI: 只取文本消息；type=3/4 是职位卡片与系统推广，不是对话内容
            if item.get("type") != 1:
                continue
            text = BossChatTextMessage.model_validate(item)
            if not text.body.text.strip():
                continue
            messages.append(
                ChatMessage(
                    sender="hr" if text.sender.uid == boss_uid else "me",
                    content=text.body.text,
                    created_at=datetime.fromtimestamp(text.time / 1000),
                )
            )
        return messages

    async def _click_continue(self) -> tuple[str, list[ChatMessage]]:
        # AI: 点击即发起 getBossData 与 historyMsg，用 expect_response 包住触发动作
        async with (
            self.page.expect_response(self._is_boss_data) as boss_info,
            self.page.expect_response(self._is_history) as history_info,
        ):
            await self._continue_locator.click()
            await self.page.wait_for_url("**/web/geek/chat**")
        boss_data = (await (await boss_info.value).json())["zpData"]["data"]
        messages = self._parse_messages(
            await (await history_info.value).json(), boss_uid=boss_data["bossId"]
        )
        return boss_data["encryptJobId"], messages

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
        await pw_expect(self._continue_locator.or_(self._start_locator)).to_be_visible()
        # AI: 上一行已保证两个入口之一可见，这里要问的是「哪一个可见」而非「哪一个存在」；count 会把隐藏的同名链接也算进来
        if await self._continue_locator.is_visible():
            return await self._greet_from_thread(message=message)
        return await self._greet_from_modal(message=message)

    async def _greet_from_modal(self, *, message: str) -> BossChatSnapshot:
        # AI: 首次弹描述框不跳转，不发 historyMsg，拿不到既有会话
        await self._start_locator.click()
        modal_input_locator = self.page.get_by_placeholder("请简短描述您的问题")
        # AI: 带超时的断言替代瞬时 is_visible，等待弹框渲染完成
        await pw_expect(modal_input_locator).to_be_visible()
        # AI: 弹框发送控件无 button role，只能用 class 定位；实测弹框内该类唯一
        return await self._send_and_verify(
            message=message,
            area_locator=modal_input_locator,
            send_locator=self.page.locator(".send-message"),
        )

    async def _greet_from_thread(self, *, message: str) -> BossChatSnapshot:
        actual, messages = await self._click_continue()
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
        return await self._send_and_verify(
            message=message,
            area_locator=self.page.locator("#chat-input"),
            send_locator=self.page.get_by_role("button", name="发送", exact=True),
        )

    async def _send_and_verify(
        self,
        *,
        message: str,
        area_locator: Locator,
        send_locator: Locator,
    ) -> BossChatSnapshot:
        await self._send(
            area_locator=area_locator, send_locator=send_locator, message=message
        )
        # AI: 回岗位页核对；入口未切到「继续沟通」即消息没落库，等到超时便判失败
        await self.page.goto(self.target.job_url, wait_until="domcontentloaded")
        await pw_expect(self._continue_locator).to_be_visible()
        actual, messages = await self._click_continue()
        if actual != self.target.job_id:
            raise ActionFailure(
                f"聊天页岗位与目标不符：期望 {self.target.job_id}，实际 {actual}"
            )
        # AI: 入口已切换而历史里没有这句话术，说明没落库，判失败而不是重发
        if not messages:
            raise ActionFailure("话术已发送但会话中没有该消息")
        return BossChatSnapshot.from_history(
            job_id=self.target.job_id, messages=messages, greeting=message
        )
