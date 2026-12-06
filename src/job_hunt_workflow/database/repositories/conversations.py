from sqlalchemy import select

from job_hunt_workflow.database.models import ConversationModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import Conversation


class ConversationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def save(self, conversation: Conversation) -> None:
        with self.database.session() as session:
            existing = session.get(ConversationModel, conversation.id)
            values = conversation.model_dump(mode="json", exclude={"id"})
            if existing is None:
                session.add(ConversationModel(id=conversation.id, **values))
            else:
                for key, value in values.items():
                    setattr(existing, key, value)

    def list_for_job(self, platform: str, job_id: str) -> list[ConversationModel]:
        # AI: 按岗位查历史会话，避免重复对外动作
        with self.database.session() as session:
            stmt = (
                select(ConversationModel)
                .where(
                    ConversationModel.platform == platform,
                    ConversationModel.job_id == job_id,
                )
                .order_by(ConversationModel.created_at.desc())
            )
            return list(session.scalars(stmt).all())
