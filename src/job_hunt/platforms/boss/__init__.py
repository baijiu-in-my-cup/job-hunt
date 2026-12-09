import asyncio
from collections.abc import AsyncIterator
from datetime import datetime

from pydantic import BaseModel, Field, model_validator
from rebrowser_playwright.async_api import Page
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt.schemas import (
    ActionStatus,
    Conversation,
    ConversationStatus,
    DeliveryTarget,
    JobPosting,
    TimeInterval,
)

from .collect import CollectOptions, CollectWorker
from .delivery import ChatWorker

# AI: 非 AI 开启的两种动作合并为 taken_over，是人还是 HR 先开口留在 messages 首条
CONVERSATION_STATUS_BY_ACTION: dict[ActionStatus, ConversationStatus] = {
    "succeeded": "greeted",
    "failed": "failed",
    "created_by_human": "taken_over",
    "created_by_hr": "taken_over",
}


class ChatOptions(BaseModel):
    greeting_interval: TimeInterval = Field(
        default_factory=lambda: TimeInterval(min_seconds=60.0, max_seconds=120.0),
        description="打招呼之间的随机等待区间（秒）；BOSS 风控严格，不建议最小值低于 60",
    )

    @model_validator(mode="after")
    def validate_interval(self) -> ChatOptions:
        # AI: 间隔只从配置文件来，上限防的是手写离谱值，不是日常调参
        if self.greeting_interval.max_seconds > 300:
            raise ValueError("greeting_interval 的最大值不能超过 300 秒")
        return self


class BossPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    async def expect_to_login(self) -> None:
        await self.page.goto("https://www.zhipin.com/", wait_until="domcontentloaded")
        # AI: 未登录访问首页不跳转，改判已登录才渲染的元素
        await pw_expect(
            self.page.get_by_role("link", name="消息", exact=True)
        ).to_be_visible()
        await pw_expect(
            self.page.get_by_role("link", name="登录/注册", exact=True)
        ).not_to_be_visible()

    async def collect(
        self, options: CollectOptions | None = None
    ) -> AsyncIterator[JobPosting]:
        # AI: 平台层只产出领域数据；运行记录与异常兜底属于 service，避免平台认识运行记录模型
        options = options or CollectOptions()
        await self.expect_to_login()
        collect_worker = CollectWorker(page=self.page, options=options)
        async for job_item in collect_worker.run():
            yield job_item

    async def chat(
        self,
        targets: list[DeliveryTarget],
        options: ChatOptions | None = None,
    ) -> AsyncIterator[Conversation]:
        options = options or ChatOptions()
        await self.expect_to_login()
        for index, target in enumerate(targets):
            started_at = datetime.now()
            result = await ChatWorker(page=self.page, target=target).run()
            yield Conversation(
                platform=target.platform,
                job_id=target.job_id,
                # AI: 会话只记阶段；succeeded 含此前已发，本次是否真发不落库
                status=CONVERSATION_STATUS_BY_ACTION[result.status],
                # AI: 没发出去的才留着待发内容，发出去或本就发过的都清空
                pending_message=target.pending_message
                if result.status == "failed"
                else "",
                error=result.error,
                messages=result.messages,
                created_at=started_at,
                updated_at=datetime.now(),
            )
            if index < len(targets) - 1:
                await asyncio.sleep(options.greeting_interval.sample())
