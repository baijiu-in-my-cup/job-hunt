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

from job_hunt_workflow.config import WORKSPACE_DIR, JobHuntOptions
from job_hunt_workflow.schemas import EvaluationItem
from job_hunt_workflow.service import JobHuntService

# AI: dest 用 section__field 约定，命令行参数与 TOML 键因此一一对应，新增参数不需要再登记映射表；
# 非配置项（分发句柄、环境文件、子命令名）显式排除，避免被当成配置字段
_RESERVED_DESTS = frozenset({"handler", "env_file", "command", "action", "help"})

# AI: 根级路径字段在命令行给相对路径时统一锚定到 WORKSPACE_DIR，与 TOML 内的相对路径同基准
_PATH_FIELDS = frozenset({"db", "browser_storage_state"})


def _config_overrides(namespace: argparse.Namespace) -> dict[str, object]:
    # AI: 产出的是「待覆盖进配置的嵌套结构」，形状对齐 TOML 的 section 层级，不是命令行参数的镜像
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

    async def run(self) -> None:
        with self.service() as service:
            event = await service.collect.run(
                browser_storage_state=self.config.browser_storage_state,
                options=self.config.collect,
                event_type="boss.collect",
            )
        print(event)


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

    async def run(self) -> None:
        with self.service() as service:
            event = await service.delivery.run(
                browser_storage_state=self.config.browser_storage_state,
                limit=self.config.delivery.limit,
                options=self.config.delivery,
                event_type="boss.deliver",
            )
        print(event)


class EvalCommand(ServiceCommand):
    # AI: 三个 eval 动作参数集完全相同，差异只在各自的 run，所以参数声明放在这一层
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


# TODO:我对eval 模块没有run 刚到一点疑惑。我想规范 输出，都使用event log的pydantic
class EvalPendingCommand(EvalCommand):
    name = "pending"
    help = "列出待评估岗位"

    async def run(self) -> None:
        with self.service() as service:
            result = service.eval.pending(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
            )
        # AI: 查询结果是原始数据，没有 EventLog 的 JSON 形态，显式序列化保证输出可被 agent 解析
        print(json.dumps(result, ensure_ascii=False, indent=2))


class EvalContextCommand(EvalCommand):
    name = "context"
    help = "组装评估上下文"

    async def run(self) -> None:
        with self.service() as service:
            result = service.eval.context(
                limit=self.config.eval.limit,
                platform=self.config.eval.platform,
                resume_dir=self.config.eval.resume_dir,
            )
        # AI: 上下文同样是原始数据，显式序列化，形态与 eval pending 保持一致
        print(json.dumps(result, ensure_ascii=False, indent=2))


class EvalApplyCommand(EvalCommand):
    name = "apply"
    help = "从 stdin 写入评估结果"

    async def run(self) -> None:
        # AI: 评估结论由 agent 判断后经 stdin 传入，CLI 不做任何推断；
        # 先读完 stdin 再建连，避免数据库连接在等待输入期间被占住
        items = TypeAdapter(list[EvaluationItem]).validate_json(sys.stdin.read())
        with self.service() as service:
            event = service.eval.apply(items=items, event_type="boss.eval")
        print(event)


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
    # TODO:帮助我理解这里的结构，这里为什么不是(CollectCommand, DeliverCommand,EvalPendingCommand,...)啊？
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
    return JobHuntOptions.build(cli_args=_config_overrides(args))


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
