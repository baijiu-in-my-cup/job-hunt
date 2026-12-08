import argparse
import os
import pathlib
import tomllib
from typing import Annotated, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from job_hunt_workflow.platforms.boss import ChatOptions
from job_hunt_workflow.platforms.boss.collect import CollectOptions

WORKSPACE_DIR = pathlib.Path(__file__).resolve().parents[2]
if _WORKSPACE_DIR := os.environ.get("WORKSPACE_DIR"):
    WORKSPACE_DIR = pathlib.Path(_WORKSPACE_DIR).resolve()
CONFIG_TOML_PATH = WORKSPACE_DIR / "input/job_hunt-boss.toml"


WorkspacePath = Annotated[
    pathlib.Path,
    BeforeValidator(lambda v: (WORKSPACE_DIR / v).resolve()),
]


class EvalOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(
        default=5,
        ge=1,
        description="一次评估的岗位数量上限，对应 eval context",
    )
    platform: str = Field(
        default="",
        description="限定评估的平台，空字符串表示全部平台",
    )
    resume_dir: WorkspacePath = Field(
        default=WORKSPACE_DIR / "input/resume",
        description="简历 JSON 所在目录，相对路径基于 WORKSPACE_DIR 解析；目录内应只有一份 JSON",
    )


class DeliveryOptions(ChatOptions):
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
    browser_storage_state: WorkspacePath = Field(
        default=WORKSPACE_DIR / "output/job-data/browser-storage-state/boss.json",
        description="浏览器 storage state（Playwright 登录态）JSON 路径，相对路径基于 WORKSPACE_DIR 解析",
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

    @classmethod
    def build(
        cls,
        *,
        toml_path: pathlib.Path | None = CONFIG_TOML_PATH,
        cli_args: argparse.Namespace | None = None,
        section: str | None = None,
    ) -> Self:
        # AI: TOML 与命令行在此合成一份 mapping，单次 model_validate 构造；
        # 配置文件缺失不报错，直接落到模型默认值，便于新环境未复制示例也能跑
        data: dict[str, object] = {}
        if toml_path is not None and toml_path.is_file():
            # AI: 用文本读再 loads，二进制模式下不能带 encoding，这里要确保按 UTF-8 解析
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        if cli_args is not None:
            overrides = convert_cli_args_to_overrides(cli_args, section)
            data = merge_overrides(data, overrides)
        return cls.model_validate(data)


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


# AI: 模型字段分两类——BaseModel 类型的是配置节，其余是根级标量（db、browser_storage_state）。
# 这份派生替代了手写白名单：新增一节或一个根级字段，分类自动跟上
_SECTION_MODELS: dict[str, type[BaseModel]] = {
    name: annotation
    for name, field in JobHuntConfig.model_fields.items()
    if isinstance(annotation := field.annotation, type)
    and issubclass(annotation, BaseModel)
}
_ROOT_FIELDS = frozenset(JobHuntConfig.model_fields) - frozenset(_SECTION_MODELS)


def convert_cli_args_to_overrides(
    args: argparse.Namespace, section: str | None
) -> dict[str, object]:
    # AI: 参数名即字段名，归属由命令类声明的 config_section 决定，不需要把结构写进 dest；
    # 不在模型字段里的 dest（handler/command/action/env_file）天然被跳过
    section_fields = _SECTION_MODELS[section].model_fields if section else {}
    overrides: dict[str, object] = {}
    fields: dict[str, object] = {}
    for dest, value in vars(args).items():
        # AI: 配置项统一用 SUPPRESS 作默认值，未给出就不在 Namespace 里，不需要判空
        if dest in _ROOT_FIELDS:
            overrides[dest] = value
        elif dest in section_fields:
            fields[dest] = value
    if section is not None and fields:
        overrides[section] = fields
    return overrides
