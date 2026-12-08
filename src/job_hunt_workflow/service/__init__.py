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
    def __init__(
        self, *, database_path: pathlib.Path, resume_dir: pathlib.Path
    ) -> None:
        # AI: 两个入参都是 Path，关键字传参避免调用点靠顺序区分；service 只认识它真正用到的目录，
        # 不再持有整个 workspace
        self.resume_dir = resume_dir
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
    def eval(self) -> EvalService:
        return EvalService(repositories=self.repositories, resume_dir=self.resume_dir)

    @cached_property
    def collect(self) -> BossCollectService:
        return BossCollectService(self.repositories)

    @cached_property
    def delivery(self) -> BossDeliveryService:
        return BossDeliveryService(self.repositories)
