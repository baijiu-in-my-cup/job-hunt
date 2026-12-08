import pathlib
from functools import cached_property
from types import TracebackType
from typing import Self

from sqlalchemy import URL

from job_hunt_workflow.database import Database
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.service.boss_collect import BossCollectService
from job_hunt_workflow.service.delivery import BossDeliveryService
from job_hunt_workflow.service.evaluation import EvaluationService


class JobHuntService:
    def __init__(self, *, database_path: pathlib.Path) -> None:
        # AI: service 只持有数据库这一类基础设施；简历目录属于 eval 的输入，
        # 由需要它的方法在调用时给出，避免 collect/deliver 也被迫知道这个路径
        self._database = Database(URL.create("sqlite", database=str(database_path)))
        self.repositories = Repositories(self._database)

    def __enter__(self) -> Self:
        self._database.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_val: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        self._database.disconnect()

    @cached_property
    def eval(self) -> EvaluationService:
        # AI: 属性名与 CLI 子命令保持一致（eval），实现层用全称避免与内置函数同名
        return EvaluationService(self.repositories)

    @cached_property
    def collect(self) -> BossCollectService:
        return BossCollectService(self.repositories)

    @cached_property
    def delivery(self) -> BossDeliveryService:
        return BossDeliveryService(self.repositories)
