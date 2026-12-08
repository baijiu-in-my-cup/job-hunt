import pathlib
from functools import cached_property
from types import TracebackType
from typing import Self

from sqlalchemy import URL

from job_hunt_workflow.database import Database
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.service.boss_collect import BossCollectService
from job_hunt_workflow.service.delivery import BossDeliveryService
from job_hunt_workflow.service.eval import EvalService


class JobHuntService:
    def __init__(self, database_path: pathlib.Path, workspace: pathlib.Path) -> None:
        self.workspace = workspace
        # AI: 驱动名只在这里出现一次，调用方只负责给出文件路径；
        # Database 构造会建父目录与 engine，但不会真正连接
        self._database = Database(URL.create("sqlite", database=str(database_path)))
        self.repositories = Repositories(self._database)

    def __enter__(self) -> Self:
        # AI: 建表与连接同属「一次命令」的寿命，由 service 自己承担，
        # 调用方拿到的实例必然已连接，不会出现半初始化状态
        self._database.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_val: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        self._database.disconnect()

    # AI: 子资源首次访问才构造并缓存，保持 SDK 式延迟加载手感
    @cached_property
    def eval(self) -> EvalService:
        return EvalService(self.repositories, self.workspace)

    @cached_property
    def collect(self) -> BossCollectService:
        return BossCollectService(self.repositories)

    @cached_property
    def delivery(self) -> BossDeliveryService:
        return BossDeliveryService(self.repositories)
