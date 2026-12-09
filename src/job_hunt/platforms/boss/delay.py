import random

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DelayRange(BaseModel):
    # AI: 采集与投递共用，单独成模块避免 __init__ 与 collect 互相导入
    model_config = ConfigDict(extra="forbid")

    min_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="随机等待区间的下界秒数",
    )
    max_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="随机等待区间的上界秒数，必须大于等于 min_seconds",
    )

    @model_validator(mode="before")
    @classmethod
    def _accept_pair(cls, data: object) -> object:
        # AI: 命令行用 --next-page-delay 25 45 传一对值，这里统一成字段字典
        if isinstance(data, list | tuple):
            if len(data) != 2:
                raise ValueError("延迟区间需要两个值：最小秒数、最大秒数")
            low, high = data
            return {"min_seconds": low, "max_seconds": high}
        return data

    @model_validator(mode="after")
    def validate_range(self) -> DelayRange:
        if self.max_seconds < self.min_seconds:
            raise ValueError("max_seconds 不能小于 min_seconds")
        return self

    def sample(self) -> float:
        return random.uniform(self.min_seconds, self.max_seconds)
