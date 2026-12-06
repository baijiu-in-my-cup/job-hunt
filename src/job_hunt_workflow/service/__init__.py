import pathlib
from functools import cached_property

from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.service.boss_collect import BossCollectService
from job_hunt_workflow.service.delivery import BossDeliveryService
from job_hunt_workflow.service.eval import EvalService


class JobHuntService:
    def __init__(self, repositories: Repositories, workspace: pathlib.Path) -> None:
        self.repositories = repositories
        self.workspace = workspace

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
