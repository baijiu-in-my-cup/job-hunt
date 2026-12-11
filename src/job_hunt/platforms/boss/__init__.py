import asyncio
from collections.abc import AsyncIterator

from pydantic import BaseModel, Field, model_validator
from rebrowser_playwright.async_api import Page
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt.platforms import CollectOptions
from job_hunt.schemas import (
    BossChatSnapshot,
    DeliveryTarget,
    JobPosting,
    TimeInterval,
)

from .collect import CollectBossOptions, CollectWorker
from .delivery import ChatWorker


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
        options = options or CollectBossOptions()
        assert isinstance(options, CollectBossOptions), (
            "BOSS 采集必须用 CollectBossOptions"
        )
        await self.expect_to_login()
        collect_worker = CollectWorker(page=self.page, options=options)
        async for job_item in collect_worker.run():
            yield job_item

    async def chat(
        self,
        targets: list[DeliveryTarget],
        options: ChatOptions | None = None,
    ) -> AsyncIterator[BossChatSnapshot]:
        options = options or ChatOptions()
        await self.expect_to_login()
        for index, target in enumerate(targets):
            # AI: 一次打招呼的结论由平台层当场算完，service 只负责落库
            yield await ChatWorker(page=self.page, target=target).run()
            if index < len(targets) - 1:
                await asyncio.sleep(options.greeting_interval.sample())
