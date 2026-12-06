import argparse
import asyncio
import json
import os
import pathlib
import sys

from dotenv import load_dotenv
from loguru import logger
from pydantic import TypeAdapter
from sqlalchemy import URL

from job_hunt_workflow.config import (
    DeliveryOptions,
    EvalOptions,
    JobHuntConfig,
    load_config,
)
from job_hunt_workflow.database import create_database
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss.collect import CollectOptions
from job_hunt_workflow.schemas import EvaluationItem, EventLog
from job_hunt_workflow.service import JobHuntService

WORKSPACE_DIR = pathlib.Path(__file__).resolve().parents[2]

if _WORKSPACE_DIR := os.environ.get("WORKSPACE_DIR"):
    WORKSPACE_DIR = pathlib.Path(_WORKSPACE_DIR).resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="跑一次 BOSS 采集或评估")
    parser.add_argument(
        "command",
        nargs="?",
        default="collect",
        choices=["collect", "eval", "deliver"],
        help="动作，默认 collect；deliver 对意向岗位打招呼",
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=["pending", "context", "apply"],
        help="eval 子动作：pending 岗位，context 组装上下文，apply 写入评估",
    )
    parser.add_argument(
        "stage",
        nargs="?",
        default="decide",
        choices=["decide"],
        help="eval context 的阶段，默认 decide；一次输出简历与岗位",
    )
    parser.add_argument(
        "--config",
        type=pathlib.Path,
        default=WORKSPACE_DIR / "input" / "job_hunt-boss.toml",
        help="TOML 配置路径；内置默认 < 配置文件 < 命令行参数",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="不读配置文件，仅用内置默认 + 命令行参数",
    )
    parser.add_argument(
        "--env-file",
        type=pathlib.Path,
        help="环境变量文件，覆盖默认 .env；开发用 .env.develop 开 DEBUG",
    )
    parser.add_argument(
        "--page-start",
        type=int,
        help="起始页码（含），覆盖配置；滚动采集时指定下一页",
    )
    parser.add_argument(
        "--page-end",
        type=int,
        help="结束页码（含），覆盖配置",
    )
    parser.add_argument(
        "--db",
        type=pathlib.Path,
        help="SQLite 路径，覆盖配置",
    )
    parser.add_argument(
        "--state",
        type=pathlib.Path,
        help="BOSS 登录态路径，覆盖配置",
    )
    parser.add_argument(
        "--eval-limit",
        type=int,
        help="一次评估的岗位数上限，覆盖配置",
    )
    parser.add_argument(
        "--delivery-limit",
        type=int,
        help="一次投递的岗位数上限，覆盖配置",
    )
    parser.add_argument(
        "--platform",
        default="",
        help="eval 限定平台，留空表示全部平台",
    )
    parser.add_argument(
        "--min-delay",
        type=float,
        help="投递间隔最小秒数，覆盖配置；BOSS 不建议低于 60",
    )
    parser.add_argument(
        "--max-delay",
        type=float,
        help="投递间隔最大秒数，覆盖配置，必须大于等于 --min-delay",
    )
    return parser.parse_args()


def resolve_config(args: argparse.Namespace) -> JobHuntConfig:
    # AI: 配置文件不存在时静默用内置默认，便于新环境未复制示例也能跑
    if args.no_config or not args.config.exists():
        config = JobHuntConfig().with_workspace(WORKSPACE_DIR)
    else:
        config = load_config(args.config, WORKSPACE_DIR)

    collect_data = config.collect.model_dump()
    if args.page_start is not None:
        collect_data["page_start"] = args.page_start
    if args.page_end is not None:
        collect_data["page_end"] = args.page_end

    eval_data = config.eval.model_dump()
    if args.eval_limit is not None:
        eval_data["limit"] = args.eval_limit

    delivery_data = config.delivery.model_dump()
    if args.delivery_limit is not None:
        delivery_data["limit"] = args.delivery_limit
    if args.min_delay is not None:
        delivery_data["min_delay_seconds"] = args.min_delay
    if args.max_delay is not None:
        delivery_data["max_delay_seconds"] = args.max_delay

    update: dict[str, object] = {
        "collect": CollectOptions.model_validate(collect_data),
        "eval": EvalOptions.model_validate(eval_data),
        "delivery": DeliveryOptions.model_validate(delivery_data),
    }
    if args.db is not None:
        update["db"] = JobHuntConfig.resolve_path(args.db, WORKSPACE_DIR)
    if args.state is not None:
        update["state"] = JobHuntConfig.resolve_path(args.state, WORKSPACE_DIR)
    return config.model_copy(update=update)


async def run(args: argparse.Namespace) -> None:
    config = resolve_config(args)
    database = create_database(URL.create("sqlite", database=str(config.db))).connect()
    repositories = Repositories(database)
    service = JobHuntService(repositories, WORKSPACE_DIR)
    result: dict[str, object] | EventLog
    try:
        # AI: CLI 只做命令分发与展示，业务编排留在各 service
        match args.command:
            case "eval":
                match args.action:
                    case "pending":
                        result = service.eval.pending(config.eval.limit, args.platform)
                    case "context":
                        result = service.eval.context(config.eval.limit, args.platform)
                    case "apply":
                        items = TypeAdapter(list[EvaluationItem]).validate_json(
                            sys.stdin.read()
                        )
                        result = service.eval.apply(items, "boss.eval")
                    case None:
                        raise ValueError("eval 需要指定 pending、context 或 apply")
                    case _:
                        raise ValueError(f"未知 eval 动作：{args.action}")
            case "collect":
                result = await service.collect.run(
                    config.state, config.collect, "boss.collect"
                )
            case "deliver":
                result = await service.delivery.run(
                    config.state, config.delivery.limit, config.delivery, "boss.chat"
                )
            case _:
                raise ValueError(f"未知命令：{args.command}")

        if isinstance(result, EventLog):
            print(result.model_dump_json(indent=2))
        else:
            # AI: stdout 输出，供 AI 直接读取判断，不落中间文件
            print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        database.disconnect()


def run_cli() -> None:
    args = parse_args()
    if args.env_file is not None:
        # AI: --env-file 在默认 .env 之后加载并覆盖，用于切换日志级别等运行参数
        load_dotenv(args.env_file, override=True)
    logger.remove()
    logger.add(sys.stderr, level=os.environ.get("LOG_LEVEL", "INFO"))
    asyncio.run(run(args))


if __name__ == "__main__":
    run_cli()
