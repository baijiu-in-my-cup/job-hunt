import pathlib
import tomllib

from pydantic import BaseModel, Field

from job_hunt_workflow.platforms.boss import ChatOptions
from job_hunt_workflow.platforms.boss.collect import CollectOptions


class EvalOptions(BaseModel):
    limit: int = Field(
        default=5,
        ge=1,
        description="一次评估的岗位数量上限，对应 eval context",
    )


class DeliveryOptions(ChatOptions):
    limit: int = Field(
        default=5,
        ge=1,
        description="一次投递的岗位数量上限，对应 deliver",
    )


class JobHuntConfig(BaseModel):
    db: pathlib.Path = Field(
        default=pathlib.Path("output/job-data/jobs.db"),
        description="SQLite 数据库路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    state: pathlib.Path = Field(
        default=pathlib.Path("output/job-data/states/boss.json"),
        description="BOSS 登录态路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    collect: CollectOptions = Field(
        default_factory=CollectOptions,
        description="BOSS 采集筛选与延迟参数",
    )
    eval: EvalOptions = Field(
        default_factory=EvalOptions,
        description="评估批量参数",
    )
    delivery: DeliveryOptions = Field(
        default_factory=DeliveryOptions,
        description="投递批量与打招呼间隔参数",
    )

    @staticmethod
    def resolve_path(path: pathlib.Path, workspace: pathlib.Path) -> pathlib.Path:
        # AI: 配置文件用相对路径便于搬移，加载时统一锚定到 workspace
        return path if path.is_absolute() else (workspace / path).resolve()

    def with_workspace(self, workspace: pathlib.Path) -> JobHuntConfig:
        # AI: 返回新对象，避免加载器改动传入的配置实例
        return self.model_copy(
            update={
                "db": self.resolve_path(self.db, workspace),
                "state": self.resolve_path(self.state, workspace),
            }
        )


def load_config(path: pathlib.Path, workspace: pathlib.Path) -> JobHuntConfig:
    with path.open("rb") as file:
        data = tomllib.load(file)
    return JobHuntConfig.model_validate(data).with_workspace(workspace)
