from sqlalchemy.orm import Session

from job_hunt.database.repositories.conversations import ConversationRepository
from job_hunt.database.repositories.jobs import JobRepository
from job_hunt.database.repositories.traces import TraceRepository


class Repositories:
    # AI: 一个事务内的三张表入口；session 由调用方开，提交与回滚也在调用方
    def __init__(self, db_session: Session) -> None:
        self._db_session = db_session

    # AI: 子仓储每次按当前 session 现造，不缓存——缓存会把构造时的 session 固化下来
    @property
    def jobs(self) -> JobRepository:
        return JobRepository(self._db_session)

    @property
    def traces(self) -> TraceRepository:
        return TraceRepository(self._db_session)

    @property
    def conversations(self) -> ConversationRepository:
        return ConversationRepository(self._db_session)
