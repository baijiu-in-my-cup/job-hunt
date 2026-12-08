import argparse
import asyncio
import os
import pathlib
import sys
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import ClassVar

from dotenv import load_dotenv
from loguru import logger
from pydantic import TypeAdapter

from job_hunt_workflow.config import JobHuntConfig, render_example_toml
from job_hunt_workflow.schemas import EvaluationItem
from job_hunt_workflow.service import JobHuntService


class Command(ABC):
    name: ClassVar[str]
    help: ClassVar[str]
    # AI: help 是一行摘要，供父级命令列表显示；description 是 --help 里的长说明，默认没有
    description: ClassVar[str] = ""

    def __init__(self, args: argparse.Namespace, config: JobHuntConfig) -> None:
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
        parser = subparsers.add_parser(
            cls.name,
            parents=list(parents),
            help=cls.help,
            description=cls.description or None,
            # AI: description 里的示例要原样保留换行，默认 formatter 会把它压成一行
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        cls.add_arguments(parser)
        parser.set_defaults(handler=cls)

    # AI: 必须实现的方法用 abstractmethod，ty 会在实例化处报错并指出缺哪个方法；
    # 可选覆写的方法给默认实现、不写 abstractmethod，也不写 raise NotImplementedError
    @abstractmethod
    async def run(self) -> None: ...


class ServiceCommand(Command):
    @contextmanager
    def service(self) -> Generator[JobHuntService]:
        # AI: 建连与断开只在这里出现一次，命令自己的 run 只描述要做什么；
        # 上下文退出即断开，输出留在 run 里，避免连接被 print 期间占住
        with JobHuntService(database_path=self.config.db) as service:
            yield service


class CollectCommand(ServiceCommand):
    name = "collect"
    help = "采集岗位"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--page-start",
            type=int,
            dest="page_start",
            default=argparse.SUPPRESS,
            metavar="N",
            help="起始页码（含），覆盖配置",
        )
        parser.add_argument(
            "--page-end",
            type=int,
            dest="page_end",
            default=argparse.SUPPRESS,
            metavar="N",
            help="结束页码（含），覆盖配置",
        )
        parser.add_argument(
            "--min-delay",
            type=float,
            dest="min_delay_seconds",
            default=argparse.SUPPRESS,
            metavar="SECONDS",
            help="导航与滚动前最小等待秒数，覆盖配置",
        )
        parser.add_argument(
            "--max-delay",
            type=float,
            dest="max_delay_seconds",
            default=argparse.SUPPRESS,
            metavar="SECONDS",
            help="导航与滚动前最大等待秒数，覆盖配置",
        )

    async def run(self) -> None:
        with self.service() as service:
            event = await service.collect.run(
                browser_storage_state=self.config.browser_storage_state,
                options=self.config.collect,
            )
        print(event)


class DeliverCommand(ServiceCommand):
    name = "deliver"
    help = "对意向岗位打招呼"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--limit",
            type=int,
            dest="limit",
            default=argparse.SUPPRESS,
            metavar="N",
            help="一次投递的岗位数上限，覆盖配置",
        )
        parser.add_argument(
            "--min-delay",
            type=float,
            dest="min_delay_seconds",
            default=argparse.SUPPRESS,
            metavar="SECONDS",
            help="打招呼之间最小等待秒数，覆盖配置；BOSS 不建议低于 60",
        )
        parser.add_argument(
            "--max-delay",
            type=float,
            dest="max_delay_seconds",
            default=argparse.SUPPRESS,
            metavar="SECONDS",
            help="打招呼之间最大等待秒数，覆盖配置",
        )

    async def run(self) -> None:
        with self.service() as service:
            event = await service.delivery.run(
                browser_storage_state=self.config.browser_storage_state,
                limit=self.config.deliver.limit,
                options=self.config.deliver,
            )
        print(event)


class EvalCommand(ServiceCommand):
    # AI: 三个 eval 动作参数集完全相同，差异只在各自的 run，所以参数声明放在这一层
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--limit",
            type=int,
            dest="limit",
            default=argparse.SUPPRESS,
            metavar="N",
            help="一次评估的岗位数上限，覆盖配置",
        )
        parser.add_argument(
            "--platform",
            dest="platform",
            default=argparse.SUPPRESS,
            metavar="PLATFORM",
            help="限定平台，留空表示全部平台",
        )


class EvalPendingCommand(EvalCommand):
    name = "pending"
    help = "列出待评估岗位"

    async def run(self) -> None:
        with self.service() as service:
            event = service.eval.pending(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
            )
        print(event)


class EvalContextCommand(EvalCommand):
    name = "context"
    help = "组装评估上下文"

    async def run(self) -> None:
        with self.service() as service:
            event = service.eval.context(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
                resume_dir=self.config.eval.resume_dir,
            )
        print(event)


class EvalApplyCommand(EvalCommand):
    name = "apply"
    help = "从 stdin 写入评估结果"
    description = (
        "stdin 接收 JSON 数组，每个元素是一次评估结论：\n"
        "\n"
        '  {"platform": "boss",\n'
        '   "job_id": "岗位 id，取自 eval context 输出",\n'
        '   "interested": true,\n'
        '   "greeting_message": "要发送的招呼话术"}\n'
        "\n"
        "interested 为 false 表示不列入意向，greeting_message 可省略。"
    )

    async def run(self) -> None:
        # AI: 评估结论由 agent 判断后经 stdin 传入，CLI 不做任何推断；
        # 先读完 stdin 再建连，避免数据库连接在等待输入期间被占住
        items = TypeAdapter(list[EvaluationItem]).validate_json(sys.stdin.read())
        with self.service() as service:
            trace = service.eval.apply(items=items)
        print(trace)


class ConfigShowCommand(Command):
    name = "show"
    help = "打印当前生效配置"

    async def run(self) -> None:
        # AI: 只读配置不碰数据库，因此直接实现 run，不继承 ServiceCommand
        print(self.config.model_dump_json(indent=2))


class ConfigExampleCommand(Command):
    name = "example"
    help = "打印示例配置（由模型字段生成）"

    async def run(self) -> None:
        print(render_example_toml())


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
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="SQLite 数据库文件路径，覆盖配置",
    )
    common.add_argument(
        "--browser-storage-state",
        type=pathlib.Path,
        dest="browser_storage_state",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="浏览器 storage state（登录态）JSON 路径，覆盖配置",
    )

    parser = argparse.ArgumentParser(description="BOSS 岗位采集、评估与投递")
    # AI: 不给默认子命令，无参数运行只打印帮助；避免误触真实采集或投递
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="命令")
    # AI: 这里只挂顶层可直接执行的命令；eval 与 config 是命名空间，它们的子命令属于
    # 各自的二级 subparsers（见下），挂到 subparsers 上会变成顶层命令，所以不能并进本循环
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
    for command in (ConfigShowCommand, ConfigExampleCommand):
        command.register(config_actions, parents=[common])

    return parser


def run_cli() -> None:
    args = build_parser().parse_args()
    if args.env_file is not None:
        # AI: --env-file 在默认 .env 之后加载并覆盖，用于切换日志级别等运行参数
        load_dotenv(args.env_file, override=True)
    logger.remove()
    logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
    config = JobHuntConfig.build(cli_args=args)
    command: type[Command] = args.handler
    asyncio.run(command(args, config).run())
