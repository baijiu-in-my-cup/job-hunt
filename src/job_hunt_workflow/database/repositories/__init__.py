from functools import cached_property

from job_hunt_workflow.database.repositories.conversations import ConversationRepository
from job_hunt_workflow.database.repositories.event_logs import EventLogRepository
from job_hunt_workflow.database.repositories.jobs import JobRepository
from job_hunt_workflow.database.sqlite_engine import Database


class Repositories:
    def __init__(self, database: Database) -> None:
        self.database = database

    # AI: 子仓库首次访问才构造并缓存，总入口只持有数据库连接
    @cached_property
    def jobs(self) -> JobRepository:
        return JobRepository(self.database)

    @cached_property
    def events(self) -> EventLogRepository:
        return EventLogRepository(self.database)

    @cached_property
    def conversations(self) -> ConversationRepository:
        return ConversationRepository(self.database)
