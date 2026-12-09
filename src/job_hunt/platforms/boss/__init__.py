import asyncio
import random
from collections.abc import AsyncIterator
from datetime import datetime

from pydantic import BaseModel, Field, model_validator
from rebrowser_playwright.async_api import Page
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt.schemas import (
    Conversation,
    DeliveryTarget,
    JobPosting,
)

from .collect import CollectOptions, CollectWorker
from .delivery import ChatWorker


class ChatOptions(BaseModel):
    min_delay_seconds: float = Field(
        default=60.0,
        ge=0.0,
        description="打招呼之间的最小随机等待秒数，BOSS 风控严格，不建议低于 60",
    )
    max_delay_seconds: float = Field(
        default=120.0,
        ge=0.0,
        description="打招呼之间的最大随机等待秒数，必须大于等于 min_delay_seconds",
    )

    @model_validator(mode="after")
    def validate_ranges(self) -> ChatOptions:
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds 不能小于 min_delay_seconds")
        return self


class BossPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    async def expect_to_login(self) -> None:
        await self.page.goto("https://www.zhipin.com/", wait_until="domcontentloaded")
        # AI: 未登录访问首页不跳转，URL 断言在此入口恒不触发，改判已登录才渲染的元素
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
                # AI: 会话只记阶段；已发出与此前已发出都落在 greeted，本次是否真发不落库
                status="failed" if result.status == "failed" else "greeted",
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
                await asyncio.sleep(
                    random.uniform(options.min_delay_seconds, options.max_delay_seconds)
                )
