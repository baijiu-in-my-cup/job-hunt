import argparse
import asyncio
import os
import pathlib
import sys
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import ClassVar

from loguru import logger
from pydantic import TypeAdapter

from job_hunt_workflow.browser_manager import BrowserError, BrowserManager
from job_hunt_workflow.config import JobHuntConfig, render_example_toml
from job_hunt_workflow.schemas import EvaluationItem
from job_hunt_workflow.service import JobHuntService


class Command(ABC):
    name: ClassVar[str]
    help: ClassVar[str]
    # AI: help 是一行摘要，供父级命令列表显示；description 是 --help 里的长说明，默认没有
    description: ClassVar[str] = ""
    # AI: 命令名是 eval-pending 这种平铺形式，不能直接当配置节名，所以单独声明节名；
    # AI: 空串表示该命令没有同名配置节，它的参数全部走顶层字段
    section: ClassVar[str] = ""

    def __init__(self, args: argparse.Namespace, config: JobHuntConfig) -> None:
        self.args = args
        self.config = config

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        # AI: 默认无自有参数，只有公共参数（--db/--storage-state）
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
        parser.set_defaults(handler=cls, section=cls.section)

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
    section = "collect"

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
                storage_state=self.config.storage_state,
                cdp_endpoint_url=self.config.cdp_endpoint_url,
                options=self.config.collect,
            )
        print(event)


class DeliverCommand(ServiceCommand):
    name = "deliver"
    help = "对意向岗位打招呼"
    section = "deliver"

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
                storage_state=self.config.storage_state,
                cdp_endpoint_url=self.config.cdp_endpoint_url,
                limit=self.config.deliver.limit,
                options=self.config.deliver,
            )
        print(event)


class BrowserOpenCommand(Command):
    name = "browser-open"
    help = "启动本机 Chrome 并开启调试端口"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--user-data-dir",
            type=pathlib.Path,
            dest="user_data_dir",
            default=argparse.SUPPRESS,
            metavar="DIR",
            help="Chrome 用户目录，覆盖配置；必须是独立目录，用默认目录时调试端口不生效",
        )

    async def run(self) -> None:
        manager = BrowserManager(
            cdp_endpoint_url=self.config.cdp_endpoint_url,
            user_data_dir=self.config.user_data_dir,
        )
        if manager.open_browser():
            print(
                f"已启动 {self.config.cdp_endpoint_url}，用户目录 {self.config.user_data_dir}"
            )


class BrowserCloseCommand(Command):
    name = "browser-close"
    help = "关闭调试端口上的 Chrome"

    async def run(self) -> None:
        manager = BrowserManager(cdp_endpoint_url=self.config.cdp_endpoint_url)
        await manager.close_browser()
        print(f"已关闭 {self.config.cdp_endpoint_url}")


class StorageStateSaveCommand(Command):
    name = "storage-state-save"
    help = "从已登录的 Chrome 导出登录态"

    async def run(self) -> None:
        # AI: 只导出登录态、不碰数据库，所以不继承 ServiceCommand；
        # AI: 写到哪里由 config.storage_state 决定，公共参数 --storage-state 可覆盖
        async with BrowserManager(
            cdp_endpoint_url=self.config.cdp_endpoint_url
        ) as manager:
            await manager.save_storage_state(path=self.config.storage_state)
        print(self.config.storage_state)


class EvalCommand(ServiceCommand):
    # AI: 三个 eval 动作参数集完全相同，差异只在各自的 run，所以参数声明放在这一层
    section = "eval"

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
    name = "eval-pending"
    help = "列出待评估岗位"

    async def run(self) -> None:
        with self.service() as service:
            event = service.eval.pending(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
            )
        print(event)


class EvalContextualizeCommand(EvalCommand):
    name = "eval-contextualize"
    help = "组装评估上下文"

    async def run(self) -> None:
        with self.service() as service:
            event = service.eval.contextualize(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
                resume_dir=self.config.eval.resume_dir,
            )
        print(event)


class EvalApplyCommand(EvalCommand):
    name = "eval-apply"
    help = "从 stdin 写入评估结果"
    description = (
        "stdin 接收 JSON 数组，每个元素是一次评估结论：\n"
        "\n"
        '  {"platform": "boss",\n'
        '   "job_id": "岗位 id，取自 eval-contextualize 输出",\n'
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
    name = "config-show"
    help = "打印当前生效配置"

    async def run(self) -> None:
        # AI: 只读配置不碰数据库，因此直接实现 run，不继承 ServiceCommand
        print(self.config.model_dump_json(indent=2))


class ConfigExampleCommand(Command):
    name = "config-example"
    help = "打印示例配置（由模型字段生成）"

    async def run(self) -> None:
        print(render_example_toml())


def build_parser() -> argparse.ArgumentParser:
    # AI: 两个根级路径字段对所有命令都生效，做成各命令共用的父解析器；
    # AI: 命令只有一层，全部平铺，--help 一次列全
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db",
        type=pathlib.Path,
        dest="db",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="SQLite 数据库文件路径，覆盖配置",
    )
    common.add_argument(
        "--storage-state",
        type=pathlib.Path,
        dest="storage_state",
        default=argparse.SUPPRESS,
        metavar="PATH",
        help="登录态 JSON 路径，覆盖配置；storage-state-save 用它决定写到哪里",
    )
    common.add_argument(
        "--cdp",
        dest="cdp_endpoint_url",
        default=argparse.SUPPRESS,
        metavar="URL",
        help="Chrome 调试端点，覆盖配置；browser-open 从它的端口决定开哪个端口",
    )

    parser = argparse.ArgumentParser(description="BOSS 岗位采集、评估与投递")
    # AI: 不给默认子命令，无参数运行只打印帮助；避免误触真实采集或投递
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="命令")
    for command in (
        BrowserOpenCommand,
        BrowserCloseCommand,
        CollectCommand,
        DeliverCommand,
        StorageStateSaveCommand,
        EvalPendingCommand,
        EvalContextualizeCommand,
        EvalApplyCommand,
        ConfigShowCommand,
        ConfigExampleCommand,
    ):
        command.register(subparsers, parents=[common])

    return parser


def run_cli() -> None:
    args = build_parser().parse_args()
    logger.remove()
    logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
    config = JobHuntConfig.build(cli_args=args)
    command: type[Command] = args.handler
    try:
        asyncio.run(command(args, config).run())
    except BrowserError as exc:
        # AI: browser-open / browser-close 的失败是用户可修正的，只打一行到 stderr，
        # AI: 不走 logger（LOG_LEVEL 会把它吞掉），也不甩 traceback
        print(f"错误：{exc}", file=sys.stderr)
        raise SystemExit(1) from None
