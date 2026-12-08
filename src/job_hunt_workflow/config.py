import os
import pathlib
import tomllib
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from job_hunt_workflow.platforms.boss import ChatOptions
from job_hunt_workflow.platforms.boss.collect import CollectOptions

WORKSPACE_DIR = pathlib.Path(__file__).resolve().parents[2]
if _WORKSPACE_DIR := os.environ.get("WORKSPACE_DIR"):
    WORKSPACE_DIR = pathlib.Path(_WORKSPACE_DIR).resolve()
CONFIG_TOML_PATH = WORKSPACE_DIR / "input/job_hunt-boss.toml"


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
    resume_dir: pathlib.Path = Field(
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


class JobHuntOptions(BaseModel):
    # AI: 配置键写错或残留旧键（如 cities）时报错而不是静默丢弃，否则用户以为改了其实落到默认值
    model_config = ConfigDict(extra="forbid")

    db: pathlib.Path = Field(
        default=WORKSPACE_DIR / "output/job-data/jobs.db",
        description="SQLite 数据库路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    browser_storage_state: pathlib.Path = Field(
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
        cli_args: dict[str, object] | None = None,
    ) -> Self:
        # AI: TOML 与命令行在此合成一份 mapping，单次 model_validate 构造；
        # 配置文件缺失不报错，直接落到模型默认值，便于新环境未复制示例也能跑
        data: dict[str, object] = {}
        if toml_path is not None and toml_path.is_file():
            # AI: 用文本读再 loads，二进制模式下不能带 encoding，这里要确保按 UTF-8 解析
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        if cli_args:
            data = _overlay(data, cli_args)
        return cls.model_validate(data)

    # TODO：一不小心，我觉得你又复杂了，我对to_toml感觉很难受。你有没有更好的方法，在各个pydantic 去定义 dump to toml。
    def to_toml(self) -> str:
        # AI: 只为回贴进配置文件服务，根级字段与各节分开渲染；不引 tomli_w，
        # 避免为一个方向的序列化增加依赖，同时保留模型字段的稳定顺序
        lines: list[str] = []
        sections: list[tuple[str, BaseModel]] = []
        for name in type(self).model_fields:
            value = getattr(self, name)
            if isinstance(value, BaseModel):
                sections.append((name, value))
                continue
            lines.append(f"{name} = {_toml_value(value)}")
        for section_name, section in sections:
            lines.append("")
            lines.append(f"[{section_name}]")
            for field_name, field_value in section.model_dump().items():
                lines.append(f"{field_name} = {_toml_value(field_value)}")
        return "\n".join(lines) + "\n"


def _relative(path: pathlib.Path) -> pathlib.Path:
    # AI: 默认值是 WORKSPACE_DIR 下的绝对路径（含 Windows 反斜杠），
    # 渲染成相对路径才能被回贴进配置文件并在另一台机器上复用
    try:
        return path.relative_to(WORKSPACE_DIR)
    except ValueError:
        return path


def _toml_value(value: object) -> str:
    # AI: 只覆盖配置里实际出现的类型；遇到未知类型直接报错，不写一个 TOML 读不回来的表示
    if isinstance(value, pathlib.Path):
        return f'"{_relative(value).as_posix()}"'
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    raise TypeError(f"无法序列化为 TOML：{type(value).__name__}")


def _overlay(base: dict[str, object], cli_args: dict[str, object]) -> dict[str, object]:
    # AI: cli_args 只包含命令行真正给出的项，未给出的是 None 并被上层过滤，
    # 所以这里直接覆盖；嵌套 dict 必须递归，否则整节会被替换成命令行那一两项
    merged = dict(base)
    for key, value in cli_args.items():
        if isinstance(value, dict):
            section = merged.get(key)
            merged[key] = _overlay(section if isinstance(section, dict) else {}, value)
            continue
        merged[key] = value
    return merged
