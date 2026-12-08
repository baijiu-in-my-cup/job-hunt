from sqlalchemy import select

from job_hunt_workflow.database.models import ConversationModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import Conversation


class ConversationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, conversation: Conversation) -> None:
        # AI: 一岗一条会话，按业务键 upsert；id 与 created_at 只在首次插入时写
        with self.database.session() as session:
            stmt = select(ConversationModel).where(
                ConversationModel.platform == conversation.platform,
                ConversationModel.job_id == conversation.job_id,
            )
            existing = session.scalars(stmt).first()
            values = conversation.model_dump(mode="json")
            if existing is None:
                session.add(ConversationModel(**values))
            else:
                values.pop("id")
                values.pop("created_at")
                for field, value in values.items():
                    setattr(existing, field, value)

    def list_for_job(self, platform: str, job_id: str) -> list[ConversationModel]:
        # AI: 按岗位查历史会话，避免重复对外动作
        with self.database.session() as session:
            stmt = (
                select(ConversationModel)
                .where(
                    ConversationModel.platform == platform,
                    ConversationModel.job_id == job_id,
                )
                .order_by(ConversationModel.updated_at.desc())
            )
            return list(session.scalars(stmt).all())
