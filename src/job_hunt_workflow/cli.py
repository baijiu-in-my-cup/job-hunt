import argparse
import asyncio
import json
import os
import pathlib
import sys
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from contextlib import contextmanager

from dotenv import load_dotenv
from loguru import logger
from pydantic import TypeAdapter
from sqlalchemy import URL

from job_hunt_workflow.config import WORKSPACE_DIR, JobHuntOptions
from job_hunt_workflow.database import create_database
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.schemas import EvaluationItem, EventLog
from job_hunt_workflow.service import JobHuntService

# AI: dest 用 section__field 约定，命令行参数与 TOML 键因此一一对应，新增参数不需要再登记映射表；
# 非配置项（分发句柄、环境文件、子命令名）显式排除，避免被当成配置字段
_RESERVED_DESTS = frozenset({"handler", "env_file", "command", "action", "help"})

# AI: 根级路径字段在命令行给相对路径时统一锚定到 WORKSPACE_DIR，与 TOML 内的相对路径同基准
_PATH_FIELDS = frozenset({"db", "browser_storage_state"})


def _overrides(namespace: argparse.Namespace) -> dict[str, object]:
    # AI: None 表示命令行没有给出该参数，跳过而不是覆盖，否则 TOML 里的值会被 None 顶掉
    overrides: dict[str, object] = {}
    for dest, value in vars(namespace).items():
        if value is None or dest in _RESERVED_DESTS:
            continue
        if dest in _PATH_FIELDS:
            overrides[dest] = (WORKSPACE_DIR / value).resolve()
            continue
        section, _, field = dest.partition("__")
        if not field:
            overrides[section] = value
            continue
        bucket = overrides.setdefault(section, {})
        if isinstance(bucket, dict):
            bucket[field] = value
    return overrides


@contextmanager
def _service(config: JobHuntOptions) -> Generator[JobHuntService]:
    # AI: 数据库连接与命令同寿命，异常路径也必须断开，否则 sqlite 文件句柄会滞留
    database = create_database(URL.create("sqlite", database=str(config.db))).connect()
    try:
        yield JobHuntService(Repositories(database), WORKSPACE_DIR)
    finally:
        database.disconnect()


def _emit(result: dict[str, object] | EventLog) -> None:
    # AI: stdout 输出，供 AI 直接读取判断，不落中间文件
    if isinstance(result, EventLog):
        print(result.model_dump_json(indent=2))
        return
    print(json.dumps(result, ensure_ascii=False, indent=2))


class Command(ABC):
    name: str
    help: str

    def __init__(self, args: argparse.Namespace, config: JobHuntOptions) -> None:
        self.args = args
        self.config = config

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        # AI: 默认无自有参数，只有公共参数（--env-file/--db/--browser-storage-state）
        return None

    @classmethod
    def register(
        cls,
        subparsers: argparse._SubParsersAction,
        *,
        parents: Sequence[argparse.ArgumentParser] = (),
    ) -> None:
        # AI: 注册阶段只有类、没有实例（args 与 config 要等解析完才有），所以这里全用 cls；
        # 参数声明与执行放在同一个类里，新增命令只需加一个类并注册一次
        parser = subparsers.add_parser(cls.name, parents=list(parents), help=cls.help)
        cls.add_arguments(parser)
        parser.set_defaults(handler=cls)

    @abstractmethod
    async def run(self) -> None: ...


class ServiceCommand(Command):
    @abstractmethod
    async def invoke(self, service: JobHuntService) -> dict[str, object] | EventLog: ...

    async def run(self) -> None:
        # AI: 数据库生命周期与输出格式只在这里出现一次，子类只描述执行什么
        with _service(self.config) as service:
            _emit(await self.invoke(service))


class CollectCommand(ServiceCommand):
    name = "collect"
    help = "采集岗位"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--collect-page-start",
            type=int,
            dest="collect__page_start",
            metavar="N",
            help="起始页码（含），覆盖配置",
        )
        parser.add_argument(
            "--collect-page-end",
            type=int,
            dest="collect__page_end",
            metavar="N",
            help="结束页码（含），覆盖配置",
        )
        parser.add_argument(
            "--collect-min-delay",
            type=float,
            dest="collect__min_delay_seconds",
            metavar="SECONDS",
            help="导航与滚动前最小等待秒数，覆盖配置",
        )
        parser.add_argument(
            "--collect-max-delay",
            type=float,
            dest="collect__max_delay_seconds",
            metavar="SECONDS",
            help="导航与滚动前最大等待秒数，覆盖配置",
        )

    async def invoke(self, service: JobHuntService) -> EventLog:
        return await service.collect.run(
            state=self.config.browser_storage_state,
            options=self.config.collect,
            event_type="boss.collect",
        )


class DeliverCommand(ServiceCommand):
    name = "deliver"
    help = "对意向岗位打招呼"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--delivery-limit",
            type=int,
            dest="delivery__limit",
            metavar="N",
            help="一次投递的岗位数上限，覆盖配置",
        )
        parser.add_argument(
            "--delivery-min-delay",
            type=float,
            dest="delivery__min_delay_seconds",
            metavar="SECONDS",
            help="打招呼之间最小等待秒数，覆盖配置；BOSS 不建议低于 60",
        )
        parser.add_argument(
            "--delivery-max-delay",
            type=float,
            dest="delivery__max_delay_seconds",
            metavar="SECONDS",
            help="打招呼之间最大等待秒数，覆盖配置",
        )

    async def invoke(self, service: JobHuntService) -> EventLog:
        return await service.delivery.run(
            state=self.config.browser_storage_state,
            limit=self.config.delivery.limit,
            options=self.config.delivery,
            event_type="boss.chat",
        )


class EvalCommand(ServiceCommand):
    # AI: 三个 eval 动作参数集完全相同，差异只在 invoke，所以参数声明放在这一层
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--eval-limit",
            type=int,
            dest="eval__limit",
            metavar="N",
            help="一次评估的岗位数上限，覆盖配置",
        )
        parser.add_argument(
            "--eval-platform",
            dest="eval__platform",
            metavar="PLATFORM",
            help="限定平台，留空表示全部平台",
        )


class EvalPendingCommand(EvalCommand):
    name = "pending"
    help = "列出待评估岗位"

    async def invoke(self, service: JobHuntService) -> dict[str, object]:
        return service.eval.pending(
            limit=self.config.eval.limit,
            platform=self.config.eval.platform,
        )


class EvalContextCommand(EvalCommand):
    name = "context"
    help = "组装评估上下文"

    async def invoke(self, service: JobHuntService) -> dict[str, object]:
        return service.eval.context(
            limit=self.config.eval.limit,
            platform=self.config.eval.platform,
        )


class EvalApplyCommand(EvalCommand):
    name = "apply"
    help = "从 stdin 写入评估结果"

    async def invoke(self, service: JobHuntService) -> EventLog:
        # AI: 评估结论由 agent 判断后经 stdin 传入，CLI 不做任何推断
        items = TypeAdapter(list[EvaluationItem]).validate_json(sys.stdin.read())
        return service.eval.apply(items=items, event_type="boss.eval")


class ConfigShowCommand(Command):
    name = "show"
    help = "打印当前生效配置"

    async def run(self) -> None:
        # AI: 只读配置不碰数据库，因此直接实现 run，不继承 ServiceCommand
        print(self.config.to_toml(), end="")


def build_parser() -> argparse.ArgumentParser:
    # AI: 环境文件与两个根级路径字段对所有命令都生效，做成各叶子命令共用的父解析器；
    # 中间层不加参数，避免同一选项在两级定义时谁覆盖谁不明确
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--env-file",
        type=pathlib.Path,
        dest="env_file",
        metavar="PATH",
        help="额外环境变量文件，覆盖 .env 中的同名项；不传则只读 .env",
    )
    common.add_argument(
        "--db",
        type=pathlib.Path,
        dest="db",
        metavar="PATH",
        help="SQLite 数据库文件路径，覆盖配置",
    )
    common.add_argument(
        "--browser-storage-state",
        type=pathlib.Path,
        dest="browser_storage_state",
        metavar="PATH",
        help="浏览器 storage state（登录态）JSON 路径，覆盖配置",
    )

    parser = argparse.ArgumentParser(description="BOSS 岗位采集、评估与投递")
    # AI: 不给默认子命令，无参数运行只打印帮助；避免误触真实采集或投递
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="命令")

    for command in (CollectCommand, DeliverCommand):
        command.register(subparsers, parents=[common])

    eval_parser = subparsers.add_parser("eval", help="评估岗位")
    eval_actions = eval_parser.add_subparsers(
        dest="action", required=True, metavar="动作"
    )
    for command in (EvalPendingCommand, EvalContextCommand, EvalApplyCommand):
        command.register(eval_actions, parents=[common])

    config_parser = subparsers.add_parser("config", help="查看配置")
    config_actions = config_parser.add_subparsers(
        dest="action", required=True, metavar="动作"
    )
    for command in (ConfigShowCommand,):
        command.register(config_actions, parents=[common])

    return parser


def resolve_config(args: argparse.Namespace) -> JobHuntOptions:
    # AI: 配置文件只有一个固定位置（CONFIG_TOML_PATH），命令行不再提供选择入口；
    # 命令行只提交真正给出的项，与 TOML 在一次 model_validate 里合成
    return JobHuntOptions.build(cli_args=_overrides(args))


def run_cli() -> None:
    args = build_parser().parse_args()
    if args.env_file is not None:
        # AI: --env-file 在默认 .env 之后加载并覆盖，用于切换日志级别等运行参数
        load_dotenv(args.env_file, override=True)
    logger.remove()
    logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
    config = resolve_config(args)
    command: type[Command] = args.handler
    asyncio.run(command(args, config).run())


if __name__ == "__main__":
    run_cli()
