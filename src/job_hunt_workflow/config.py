import json
import os
import pathlib
import tomllib
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_serializer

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

    @field_serializer("resume_dir")
    def _dump_resume_dir(self, value: pathlib.Path) -> str:
        return _relative(value).as_posix()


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

    @field_serializer("db", "browser_storage_state")
    def _dump_path(self, value: pathlib.Path) -> str:
        # AI: 路径的对外形态是相对 WORKSPACE_DIR 的 posix 字符串，声明在字段上，
        # 序列化时不针对 TOML 特判类型
        return _relative(value).as_posix()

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

    def to_toml(self) -> str:
        # AI: mode="json" 已把嵌套模型和 Path 降成 JSON 标量，这里只需把 dict 摊成
        # TOML 的「标量在前、表在后」两段，不再按 BaseModel 实例判断层级
        return _render_toml(self.model_dump(mode="json"))


def _relative(path: pathlib.Path) -> pathlib.Path:
    # AI: 默认值是 WORKSPACE_DIR 下的绝对路径（含 Windows 反斜杠），
    # 渲染成相对路径才能被回贴进配置文件并在另一台机器上复用
    try:
        return path.relative_to(WORKSPACE_DIR)
    except ValueError:
        return path


def _render_toml(data: dict[str, object]) -> str:
    lines = [
        f"{key} = {_value(value)}"
        for key, value in data.items()
        if not isinstance(value, dict)
    ]
    for key, value in data.items():
        if isinstance(value, dict):
            lines.append("")
            lines.append(f"[{key}]")
            lines.extend(f"{name} = {_value(item)}" for name, item in value.items())
    return "\n".join(lines) + "\n"


def _value(value: object) -> str:
    # AI: TOML 标量与 JSON 同形，字符串转义直接借 json.dumps，引号与反斜杠都覆盖；
    # 遇到配置里不会出现的类型（嵌套表、日期类）直接报错，不写一个读不回来的表示
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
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
