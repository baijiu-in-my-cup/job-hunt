from sqlalchemy import select
from sqlalchemy.orm import Session

from job_hunt_workflow.database.models import ConversationModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import Conversation


class ConversationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, conversation: Conversation) -> None:
        # AI: 一岗一条会话，按业务键 upsert；id 与 created_at 只在首次插入时写
        with self.database.session() as session:
            existing = self._find(session, conversation.platform, conversation.job_id)
            values = conversation.model_dump(mode="json")
            if existing is None:
                session.add(ConversationModel(**values))
                return
            values.pop("id")
            values.pop("created_at")
            for field, value in values.items():
                setattr(existing, field, value)

    def create_if_absent(self, conversation: Conversation) -> bool:
        # AI: 评估建待发会话专用；已存在就原样保留，绝不把已打招呼的会话打回 created
        with self.database.session() as session:
            existing = self._find(session, conversation.platform, conversation.job_id)
            if existing is not None:
                return False
            session.add(ConversationModel(**conversation.model_dump(mode="json")))
            return True

    def discard_pending(self, platform: str, job_id: str) -> bool:
        # AI: 重新评估为无意向时撤回待发会话；已打招呼的是历史，不动
        with self.database.session() as session:
            existing = self._find(session, platform, job_id)
            if existing is None or existing.status != "created":
                return False
            session.delete(existing)
            return True

    @staticmethod
    def _find(session: Session, platform: str, job_id: str) -> ConversationModel | None:
        # AI: 主键是独立 UUID，业务键查询是唯一入口
        stmt = select(ConversationModel).where(
            ConversationModel.platform == platform,
            ConversationModel.job_id == job_id,
        )
        return session.scalars(stmt).first()
