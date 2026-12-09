from functools import cached_property

from job_hunt.database.repositories.conversations import ConversationRepository
from job_hunt.database.repositories.evaluations import EvaluationRepository
from job_hunt.database.repositories.jobs import JobRepository
from job_hunt.database.repositories.traces import TraceRepository
from job_hunt.database.sqlite_engine import Database


class Repositories:
    def __init__(self, database: Database) -> None:
        self.database = database

    # AI: 子仓库首次访问才构造并缓存，总入口只持有数据库连接
    @cached_property
    def jobs(self) -> JobRepository:
        return JobRepository(self.database)

    @cached_property
    def traces(self) -> TraceRepository:
        return TraceRepository(self.database)

    @cached_property
    def conversations(self) -> ConversationRepository:
        return ConversationRepository(self.database)

    @cached_property
    def evaluations(self) -> EvaluationRepository:
        return EvaluationRepository(self.database)
