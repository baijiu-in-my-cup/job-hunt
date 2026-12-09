from sqlalchemy.orm import Session

from job_hunt.database.models import ConversationModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import Conversation


class ConversationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, conversation: Conversation) -> None:
        # AI: 一岗一条会话，按主键 upsert；created_at 只在首次插入时写
        with self.database.session() as session:
            existing = self._find(session, conversation.platform, conversation.job_id)
            values = conversation.model_dump(mode="json")
            if existing is None:
                session.add(ConversationModel(**values))
                return
            values.pop("created_at")
            for field, value in values.items():
                setattr(existing, field, value)

    @staticmethod
    def _find(session: Session, platform: str, job_id: str) -> ConversationModel | None:
        # AI: 主键即业务键，get 直接命中，无需构造查询
        return session.get(ConversationModel, (platform, job_id))
