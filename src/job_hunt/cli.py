import argparse
import asyncio
import os
import sys
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import ClassVar

from loguru import logger
from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from job_hunt.browser_manager import BrowserManager
from job_hunt.config import JobHuntConfig
from job_hunt.rebrowser_detector import DetectorError
from job_hunt.schemas import EvaluationItem, PlatformEnum
from job_hunt.service import JobHuntService


class Command(ABC):
    name: ClassVar[str]
    help: ClassVar[str]
    description: ClassVar[str] = ""
    # AI: 命令名是 eval-context 平铺形式，不能当配置节名，故单独声明；空串表示无同名配置节
    section: ClassVar[str] = ""

    def __init__(self, args: argparse.Namespace, config: JobHuntConfig) -> None:
        self.args = args
        self.config = config

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        return None

    @classmethod
    def register(
        cls,
        subparsers: argparse._SubParsersAction,
        *,
        parents: Sequence[argparse.ArgumentParser] = (),
    ) -> None:
        # AI: 注册阶段只有类、没有实例，所以这里全用 cls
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

    @abstractmethod
    async def run(self) -> None: ...


class ServiceCommand(Command):
    @contextmanager
    def service(self) -> Generator[JobHuntService]:
        # AI: 建连与断开只在此处一次；输出留在 run 里，避免连接被 print 期间占住
        with JobHuntService(database_path=self.config.db) as service:
            yield service


class CollectCommand(ServiceCommand):
    # AI: 页码参数两个平台同义，声明放基类；run 与各平台的 service/options 由子类绑定
    section: ClassVar[str]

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


class CollectBossCommand(CollectCommand):
    name = "collect-boss"
    help = "采集 BOSS 岗位"
    section = "collect.boss"

    async def run(self) -> None:
        with self.service() as service:
            event = await service.collect.run(
                platform=PlatformEnum.BOSS,
                storage_state=self.config.storage_states[PlatformEnum.BOSS],
                cdp_endpoint_url=self.config.cdp_endpoint_url,
                options=self.config.collect.boss,
            )
        print(event)


class CollectJob51Command(CollectCommand):
    name = "collect-job51"
    help = "采集 51job 岗位"
    section = "collect.job51"

    async def run(self) -> None:
        with self.service() as service:
            event = await service.collect.run(
                platform=PlatformEnum.JOB51,
                storage_state=self.config.storage_states[PlatformEnum.JOB51],
                cdp_endpoint_url=self.config.cdp_endpoint_url,
                options=self.config.collect.job51,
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

    async def run(self) -> None:
        with self.service() as service:
            event = await service.delivery.run(
                storage_state=self.config.storage_states[PlatformEnum.BOSS],
                cdp_endpoint_url=self.config.cdp_endpoint_url,
                limit=self.config.deliver.limit,
                options=self.config.deliver,
            )
        print(event)


class StorageStateSaveCommand(Command):
    # AI: 只导出登录态不碰数据库，故不继承 ServiceCommand；目标是哪个平台由子类定
    platform: ClassVar[PlatformEnum]

    async def run(self) -> None:
        path = self.config.storage_states[self.platform]
        async with BrowserManager(
            cdp_endpoint_url=self.config.cdp_endpoint_url
        ) as manager:
            await manager.save_storage_state(path=path)
        print(path)


class StorageStateSaveBossCommand(StorageStateSaveCommand):
    name = "storage-state-save-boss"
    help = "从已登录的 Chrome 导出 BOSS 登录态"
    platform = PlatformEnum.BOSS


class StorageStateSaveJob51Command(StorageStateSaveCommand):
    name = "storage-state-save-job51"
    help = "从已登录的 Chrome 导出 51job 登录态"
    platform = PlatformEnum.JOB51


class EvalCommand(ServiceCommand):
    # AI: 三个 eval 动作共用 --limit，差异只在各自的 run，故参数声明放在这一层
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


class EvalContextCommand(EvalCommand):
    name = "eval-context"
    help = "组装评估上下文"

    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        super().add_arguments(parser)
        # AI: platform 是运行时参数而非配置，agent 每次必须显式指明取哪个平台的岗位
        parser.add_argument(
            "--platform",
            type=PlatformEnum,
            dest="platform",
            required=True,
            metavar="PLATFORM",
            help="本次评估的平台，取值 boss 或 job51",
        )

    async def run(self) -> None:
        with self.service() as service:
            event = service.eval.contextualize(
                limit=self.config.eval.limit,
                platform=self.args.platform,
                resume_dir=self.config.eval.resume_dir,
            )
        print(event)


class EvalApplyCommand(EvalCommand):
    name = "eval-apply"
    help = "从 stdin 写入评估结果"
    description = (
        "stdin 接收 JSON 数组，每个元素是一次评估结论：\n"
        "\n"
        '  {"platform": "job51|boss",\n'
        '   "job_id": "岗位 id，取自 eval-context 输出",\n'
        '   "interested": true,\n'
        '   "greeting_message": "要发送的招呼话术"}\n'
        "\n"
        "interested 为 false 表示不列入意向，greeting_message 可省略。"
    )

    async def run(self) -> None:
        # AI: 结论由 agent 经 stdin 传入，CLI 不做推断；先读完再建连，避免连接占在等待输入期间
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


def build_parser() -> argparse.ArgumentParser:
    # AI: CDP 端点由使用者启动浏览器时决定，必须留出口；其余路径一律只走配置
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--cdp",
        dest="cdp_endpoint_url",
        default=argparse.SUPPRESS,
        metavar="URL",
        help="Chrome 调试端点，覆盖配置；浏览器需由外部启动并开启该端口",
    )

    parser = argparse.ArgumentParser(description="岗位采集、评估与投递")
    # AI: 不给默认子命令，无参数运行只打印帮助；避免误触真实采集或投递
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="命令")
    for command in (
        CollectBossCommand,
        CollectJob51Command,
        DeliverCommand,
        StorageStateSaveBossCommand,
        StorageStateSaveJob51Command,
        EvalContextCommand,
        EvalApplyCommand,
        ConfigShowCommand,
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
    # AI: 只收窄输入校验错误，程序自身的 bug 仍保留完整堆栈
    except PydanticValidationError as exc:
        for error in exc.errors():
            print(error["msg"], file=sys.stderr)
        sys.exit(1)
    # AI: 门禁未放行是可预期的中止，原文照打后退出，不走 traceback
    except DetectorError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
