import argparse
import os
import pathlib
import tomllib
from collections.abc import Mapping
from typing import Annotated, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.fields import FieldInfo

from job_hunt_workflow.platforms.boss import ChatOptions
from job_hunt_workflow.platforms.boss.collect import CollectOptions


def _resolve_workspace() -> pathlib.Path:
    # AI: 环境变量优先（.env 已由包 __init__ 提前加载）；否则从包位置向上找 pyproject.toml。
    # AI: 不用固定的 parents[N]，避免非 editable 安装时把工作区锚到 site-packages 上
    if env := os.environ.get("WORKSPACE_DIR"):
        return pathlib.Path(env).resolve()
    for parent in pathlib.Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    raise RuntimeError(
        "无法定位工作区：未找到 pyproject.toml，请设置 WORKSPACE_DIR 环境变量"
    )


WORKSPACE_DIR = _resolve_workspace()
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
        # AI: TOML 与命令行在此合成一份 mapping，单次 model_validate 构造；
        # 配置文件缺失不报错，直接落到模型默认值，便于新环境未复制示例也能跑
        data: dict[str, object] = {}
        if toml_path is not None and toml_path.is_file():
            # AI: 用文本读再 loads，二进制模式下不能带 encoding，这里要确保按 UTF-8 解析
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        if cli_args is not None:
            overrides = convert_cli_args_to_overrides(cli_args)
            data = merge_overrides(data, overrides)
        return cls.model_validate(data)

    @classmethod
    def section_fields(cls, name: str) -> Mapping[str, FieldInfo]:
        # AI: 命令名即配置节名，取该节模型的字段名集合；名字对不上或不是模型时返回空
        field = cls.model_fields.get(name)
        annotation = field.annotation if field is not None else None
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return annotation.model_fields
        return {}


EXAMPLE_HEADER = """\
# BOSS 岗位采集与投递配置（TOML）
#
# 本文件由 `python -m job_hunt_workflow config example` 从模型字段生成，请勿手工维护。
# 未取消注释的键一律不生效，等同于没有这一行；默认值只存在于模型字段里。
#
# 用法：写入 {WORKSPACE_DIR}/input/job_hunt-boss.toml，只取消注释你确实要改的项。
# 生效顺序：模型默认值 < input/job_hunt-boss.toml < 命令行参数"""


def _format_default(value: object) -> str:
    # AI: 路径默认值是本机绝对路径，落在工作区内才转相对，避免示例写死本机目录
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, pathlib.Path):
        if value.is_relative_to(WORKSPACE_DIR):
            value = value.relative_to(WORKSPACE_DIR)
        return f'"{value.as_posix()}"'
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join(_format_default(item) for item in value) + "]"
    return str(value)


def _render_field(name: str, field: FieldInfo) -> list[str]:
    lines = [f"# {field.description}"] if field.description else []
    default = field.get_default(call_default_factory=True)
    lines.append(f"# {name} = {_format_default(default)}")
    return lines


def render_example_toml() -> str:
    # AI: 示例配置是生成物，键名、默认值、合法值都只有模型字段这一份真源，不会再与代码漂移
    lines = [EXAMPLE_HEADER]
    sections: list[tuple[str, str, dict[str, FieldInfo]]] = []
    for name, field in JobHuntConfig.model_fields.items():
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            sections.append((name, field.description or "", annotation.model_fields))
            continue
        lines.append("")
        lines.extend(_render_field(name, field))
    for name, description, fields in sections:
        lines.extend(["", "# " + "=" * 60, f"# {description}", f"[{name}]", ""])
        for key, field in fields.items():
            lines.extend(_render_field(key, field))
            lines.append("")
    return "\n".join(lines) + "\n"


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
    # AI: 命令名即配置节名。Namespace 里的键分三类：本节字段归入 [命令名]，顶层字段
    # （db、browser_storage_state）留在顶层，其余（handler/command/action/env_file）
    # 两边都不在，直接跳过
    command: str = getattr(args, "command", "")
    fields = JobHuntConfig.section_fields(command)
    overrides: dict[str, object] = {}
    section: dict[str, object] = {}
    for dest, value in vars(args).items():
        # AI: 配置项统一用 SUPPRESS 作默认值，未给出就不在 Namespace 里，不需要判空
        if dest in fields:
            section[dest] = value
        elif dest in JobHuntConfig.model_fields:
            overrides[dest] = value
    if section:
        overrides[command] = section
    return overrides
