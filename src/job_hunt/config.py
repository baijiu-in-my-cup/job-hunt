import argparse
import os
import pathlib
import tomllib
from collections.abc import Mapping
from typing import Annotated, Self

from dotenv import load_dotenv
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.fields import FieldInfo

from job_hunt.platforms.boss import ChatOptions
from job_hunt.platforms.boss.collect import CollectBossOptions
from job_hunt.platforms.job51.collect import CollectJob51Options
from job_hunt.schemas import PlatformEnum

# AI: 工作区的默认位置，全包只有这一处定义
WORKSPACE_HOME = pathlib.Path.home() / ".job-hunt"

# AI: load_dotenv 不覆盖已存在的键，进程环境变量优先；必须在算 WORKSPACE_DIR 之前执行
load_dotenv(WORKSPACE_HOME / ".env")

# AI: 环境变量带前缀，避免与其它工具的 WORKSPACE_DIR 撞名；没设就落默认目录
WORKSPACE_DIR = pathlib.Path(
    os.environ.get("JOB_HUNT_WORKSPACE_DIR") or WORKSPACE_HOME
).resolve()
CONFIG_TOML_PATH = WORKSPACE_DIR / "input/job_hun.toml"


type WorkspacePath = Annotated[
    pathlib.Path,
    BeforeValidator(lambda v: (WORKSPACE_DIR / v).resolve()),
]


def _default_storage_states() -> dict[PlatformEnum, WorkspacePath]:
    return {
        PlatformEnum.BOSS: WORKSPACE_DIR / "browser-storage-state/boss.json",
        PlatformEnum.JOB51: WORKSPACE_DIR / "browser-storage-state/job51.json",
    }


class CollectSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    boss: CollectBossOptions = Field(
        default_factory=CollectBossOptions,
        description="BOSS 采集筛选与延迟参数",
    )
    job51: CollectJob51Options = Field(
        default_factory=CollectJob51Options,
        description="51job 采集筛选与延迟参数",
    )


class EvalOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(
        default=5,
        ge=1,
        description="一次评估的岗位数量上限，对应 eval-context",
    )
    resume_dir: WorkspacePath = Field(
        default=WORKSPACE_DIR / "input/resume",
        description="简历 JSON 所在目录，相对路径基于 WORKSPACE_DIR 解析；目录内有多份时取修改时间最新的一份",
    )


class DeliverOptions(ChatOptions):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(
        default=5,
        ge=1,
        description="一次投递的岗位数量上限，对应 deliver",
    )


class JobHuntConfig(BaseModel):
    # AI: 配置键写错或残留旧键（如 cities）时报错而不是静默丢弃，否则用户以为改了其实落到默认值
    model_config = ConfigDict(extra="forbid")

    db: WorkspacePath = Field(
        default=WORKSPACE_DIR / "output/job-data/jobs.db",
        description="SQLite 数据库路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    storage_states: dict[PlatformEnum, WorkspacePath] = Field(
        default_factory=_default_storage_states,
        description="各平台登录态（Playwright storage state）JSON 路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    cdp_endpoint_url: str = Field(
        default="http://127.0.0.1:9222",
        description="Chrome 远程调试端点，采集、投递与导出共用；浏览器需由外部启动并开启该端口",
    )
    collect: CollectSections = Field(
        default_factory=CollectSections,
        description="按平台区分的采集筛选与延迟参数",
    )
    eval: EvalOptions = Field(
        default_factory=EvalOptions,
        description="评估批量参数",
    )
    deliver: DeliverOptions = Field(
        default_factory=DeliverOptions,
        description="投递批量与打招呼间隔参数",
    )

    @classmethod
    def build(
        cls,
        *,
        toml_path: pathlib.Path | None = CONFIG_TOML_PATH,
        cli_args: argparse.Namespace | None = None,
    ) -> Self:
        # AI: TOML 与命令行在此合成一份 mapping，单次 model_validate 构造；配置文件缺失就落默认值
        data: dict[str, object] = {}
        if toml_path is not None and toml_path.is_file():
            # AI: 用文本读再 loads：二进制模式不能带 encoding，这里要确保按 UTF-8 解析
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        if cli_args is not None:
            overrides = convert_cli_args_to_overrides(cli_args)
            data = merge_overrides(data, overrides)
        return cls.model_validate(data)

    @classmethod
    def section_fields(cls, name: str) -> Mapping[str, FieldInfo]:
        # AI: 支持 collect.boss 这类点号路径，逐层取到叶子模型的字段
        model: type[BaseModel] = cls
        for part in name.split("."):
            field = model.model_fields.get(part)
            nested = _model_of(field) if field is not None else None
            if nested is None:
                return {}
            model = nested
        return model.model_fields


def _model_of(field: FieldInfo) -> type[BaseModel] | None:
    annotation = field.annotation
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    return None


def merge_overrides(
    base: dict[str, object], overrides: dict[str, object]
) -> dict[str, object]:
    merged = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict):
            section = merged.get(key)
            merged[key] = merge_overrides(
                section if isinstance(section, dict) else {}, value
            )
            continue
        merged[key] = value
    return merged


def convert_cli_args_to_overrides(args: argparse.Namespace) -> dict[str, object]:
    # AI: 配置节名由命令类声明而非命令名推导（命令名是 eval-context 这种平铺形式）
    section_name: str = getattr(args, "section", "")
    fields = JobHuntConfig.section_fields(section_name)
    overrides: dict[str, object] = {}
    section_values: dict[str, object] = {}
    for dest, value in vars(args).items():
        # AI: 配置项统一用 SUPPRESS 作默认值，未给出就不在 Namespace 里，不需要判空
        if dest in fields:
            section_values[dest] = value
        elif dest in JobHuntConfig.model_fields:
            overrides[dest] = value
    if section_values:
        if section_name:
            # AI: 点号节名（如 collect.boss）要拆成嵌套 dict，Pydantic 才能对上子模型
            for part in reversed(section_name.split(".")):
                section_values = {part: section_values}
        overrides = merge_overrides(overrides, section_values)
    return overrides
