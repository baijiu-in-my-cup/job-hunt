import argparse
import json
import os
import pathlib
import tomllib
from collections.abc import Mapping
from typing import Annotated, Self

from dotenv import load_dotenv
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from pydantic.fields import FieldInfo

from job_hunt.platforms.boss import ChatOptions
from job_hunt.platforms.boss.collect import CollectOptions
from job_hunt.schemas import PlatformEnum

# AI: 工作区的默认位置，全包只有这一处定义
WORKSPACE_HOME = pathlib.Path.home() / ".job-hunt"

# AI: load_dotenv 不覆盖已存在的键，进程环境变量优先；必须在算 WORKSPACE_DIR 之前执行
load_dotenv(WORKSPACE_HOME / ".env")

# AI: 环境变量带前缀，避免与其它工具的 WORKSPACE_DIR 撞名；没设就落默认目录
WORKSPACE_DIR = pathlib.Path(
    os.environ.get("JOB_HUNT_WORKSPACE_DIR") or WORKSPACE_HOME
).resolve()
CONFIG_TOML_PATH = WORKSPACE_DIR / "input/job_hunt-boss.toml"


type WorkspacePath = Annotated[
    pathlib.Path,
    BeforeValidator(lambda v: (WORKSPACE_DIR / v).resolve()),
]


def _blank_as_none(value: object) -> object:
    # AI: 配置里留空与不写同义，在入口归一成 None，字段内部只有「限定某平台 / 全部平台」两态
    return None if isinstance(value, str) and not value.strip() else value


type PlatformFilter = Annotated[PlatformEnum | None, BeforeValidator(_blank_as_none)]


class EvalOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(
        default=5,
        ge=1,
        description="一次评估的岗位数量上限，对应 eval-context",
    )
    platform: PlatformFilter = Field(
        default=None,
        description="限定评估的平台；不写、null 或空串都表示全部平台",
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
    storage_state: WorkspacePath = Field(
        default=WORKSPACE_DIR / "browser-storage-state/boss.json",
        description="登录态（Playwright storage state）JSON 路径，相对路径基于 WORKSPACE_DIR 解析",
    )
    cdp_endpoint_url: str = Field(
        default="http://127.0.0.1:9222",
        description="Chrome 远程调试端点，采集、投递与导出共用；浏览器需由外部启动并开启该端口",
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
        # AI: 按节名取该节模型的字段；名字对不上或不是模型时返回空
        field = cls.model_fields.get(name)
        model = _model_of(field) if field is not None else None
        return model.model_fields if model is not None else {}


EXAMPLE_HEADER = f"""\
# BOSS 岗位采集与投递配置（TOML）
#
# 本文件由 `job-hunt config-example` 从模型字段生成，请勿手工维护。
# 未取消注释的键一律不生效，等同于没有这一行；默认值只存在于模型字段里。
#
# 用法：写入 {CONFIG_TOML_PATH}，只取消注释你确实要改的项。
# 生效顺序：模型默认值 < 配置文件 < 命令行参数"""


def _format_default(value: object) -> str:
    # AI: 路径默认值落在工作区内才转相对，避免示例写死本机目录；其余类型交给 json
    if isinstance(value, pathlib.Path):
        relative = (
            value.relative_to(WORKSPACE_DIR)
            if value.is_relative_to(WORKSPACE_DIR)
            else value
        )
        return json.dumps(relative.as_posix(), ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def _model_of(field: FieldInfo) -> type[BaseModel] | None:
    annotation = field.annotation
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    return None


def _field_lines(name: str, field: FieldInfo, value: object) -> list[str]:
    note = [f"# {field.description}"] if field.description else []
    # AI: TOML 没有 null，默认值为 None 的键在示例里只留键名，语义就是「不写这一行」
    if value is None:
        return [*note, f"# {name}"]
    default = _format_default(value)
    return [*note, f"# {name} = {default}"]


def _render_section(
    prefix: str,
    model: type[BaseModel],
    description: str,
    instance: BaseModel,
) -> list[str]:
    # AI: 父表的键必须排在子表之前，否则 TOML 会把它解析成子表的键
    scalars: list[str] = []
    nested: list[str] = []
    for name, field in model.model_fields.items():
        # AI: 默认值取自实例而非字段，否则嵌套模型的类级默认会盖掉 default_factory
        value = getattr(instance, name)
        sub = _model_of(field)
        if sub is None:
            scalars.extend(["", *_field_lines(name, field, value)])
        else:
            nested.extend(
                _render_section(f"{prefix}.{name}", sub, field.description or "", value)
            )
    return ["", "# " + "=" * 60, f"# {description}", f"[{prefix}]", *scalars, *nested]


def render_example_toml() -> str:
    # AI: 顶层字段整体先输出、节后输出，与两者在 model_fields 中的顺序无关
    instance = JobHuntConfig()
    top: list[str] = []
    sections: list[str] = []
    for name, field in instance.model_fields.items():
        value = getattr(instance, name)
        model = _model_of(field)
        if model is None:
            top.extend(["", *_field_lines(name, field, value)])
        else:
            sections.extend(
                _render_section(name, model, field.description or "", value)
            )
    return "\n".join([EXAMPLE_HEADER, *top, *sections]) + "\n"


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
        overrides[section_name] = section_values
    return overrides
