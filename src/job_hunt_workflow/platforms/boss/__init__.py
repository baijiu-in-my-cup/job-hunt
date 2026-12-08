import asyncio
import random
from collections.abc import AsyncIterator
from datetime import datetime

from loguru import logger
from pydantic import BaseModel, Field, model_validator
from rebrowser_playwright.async_api import Page
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt_workflow.schemas import (
    ActionStatus,
    ChatMessage,
    Conversation,
    ConversationStatus,
    DeliveryTarget,
    EventLog,
    JobPosting,
)

from .collect import CollectOptions, CollectWorker
from .delivery import ActionFailure, ChatWorker


def _to_conversation_status(action: ActionStatus) -> ConversationStatus:
    # AI: 动作结果落为会话阶段；skipped 说明此前已打过招呼，会话同样进入 greeted
    return "greeted" if action in ("succeeded", "skipped") else "failed"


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
        await pw_expect(self.page).not_to_have_url(url_or_reg_exp="login")
        await pw_expect(
            self.page.get_by_role("link", name="登录/注册")
        ).not_to_be_visible()

    async def collect(
        self, options: CollectOptions | None = None
    ) -> AsyncIterator[EventLog | JobPosting]:
        # AI: 事件类型由产出它的地方写死，不接受外部传入——同一个方法只会干同一件事，
        # 让它可传只会多出一种写错名字却不报错的途径
        options = options or CollectOptions()
        started_at = datetime.now()
        event = EventLog(
            event_type="boss.collect",
            started_at=started_at,
            data={"options": options.model_dump()},
        )
        yield event
        await self.expect_to_login()
        collect_worker = CollectWorker(page=self.page, options=options)
        async for job_item in collect_worker.run():
            yield job_item
        event.finished_at = datetime.now()
        yield event

    async def chat(
        self,
        targets: list[DeliveryTarget],
        options: ChatOptions | None = None,
    ) -> AsyncIterator[EventLog | Conversation]:
        options = options or ChatOptions()
        started_at = datetime.now()
        event = EventLog(
            event_type="boss.deliver",
            started_at=started_at,
            data={"target_count": len(targets)},
        )
        yield event
        await self.expect_to_login()
        chat_worker = ChatWorker(page=self.page)
        counts = {"succeeded": 0, "skipped": 0, "failed": 0}
        for index, target in enumerate(targets):
            attempted_at = datetime.now()
            messages: list[ChatMessage] = []
            try:
                result = await chat_worker.perform(target)
                status, messages, error = result.status, result.messages, ""
            except ActionFailure as exc:
                # AI: 断言失败带整段 call log，截断避免污染 conversations.error
                status, error = exc.status, str(exc)[:300]
            except Exception as exc:
                # AI: 平台 DOM 异常统一落为 failed，避免单个岗位异常中断整批
                logger.exception("单个岗位打招呼出现异常")
                status, error = "failed", str(exc)[:300]
            counts[status] += 1
            finished_at = datetime.now()
            yield Conversation(
                platform=target.platform,
                job_id=target.job_id,
                action_type="chat",
                status=_to_conversation_status(status),
                attempted_at=attempted_at,
                finished_at=finished_at,
                decision_reason="列入意向，发送生成的招呼话术",
                message=target.greeting_message,
                error=error,
                messages=messages,
                created_at=attempted_at,
            )
            if index < len(targets) - 1:
                await asyncio.sleep(
                    random.uniform(options.min_delay_seconds, options.max_delay_seconds)
                )
        event.finished_at = datetime.now()
        event.data.update(counts)
        yield event
