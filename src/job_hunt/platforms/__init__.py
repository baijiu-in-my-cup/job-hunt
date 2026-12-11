from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from pydantic import BaseModel, ConfigDict, Field, model_validator
from rebrowser_playwright.async_api import Page

from job_hunt.schemas import JobPosting, TimeInterval


# AI: 公共参数只放各平台同义的项；平台专属的筛选项与 URL 编码留在各自子类
class CollectOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_start: int = Field(
        default=1,
        ge=1,
        le=100,
        description="起始页码（含）；BOSS 靠滚动加载，页码是采集上限而非站点分页",
    )
    page_end: int = Field(
        default=1,
        ge=1,
        le=100,
        description="结束页码（含），必须大于等于 page_start",
    )
    response_timeout_seconds: float = Field(
        default=10.0,
        gt=0.0,
        description="等待列表响应的秒数，超时视为该页采集失败",
    )
    next_page_interval: TimeInterval = Field(
        default_factory=lambda: TimeInterval(min_seconds=25.0, max_seconds=45.0),
        description="进入下一页前的随机等待区间（秒）；BOSS 风控严格，不建议最小值低于 25",
    )

    @model_validator(mode="after")
    def validate_ranges(self) -> CollectOptions:
        # AI: min<=max 由 TimeInterval 保证，这里只管按用途的上限
        if self.next_page_interval.max_seconds > 60:
            raise ValueError("next_page_interval 的最大值不能超过 60 秒")
        if self.page_end < self.page_start:
            raise ValueError("page_end 不能小于 page_start")
        return self


# AI: 门面基类只收两个平台共有的 page 持有与采集契约；BOSS 独占的登录/聊天留在子类
class PlatformPage(ABC):
    def __init__(self, page: Page) -> None:
        self.page = page

    @abstractmethod
    def collect(
        self, options: CollectOptions | None = None
    ) -> AsyncIterator[JobPosting]: ...
