from typing import cast

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from job_hunt.database.models import ConversationModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import Conversation

from .jobs import MAX_DELIVERY_RETRIES


class ConversationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def pending(self, limit: int, platform: str) -> list[Conversation]:
        # AI: 与 JobRepository.pending_delivery 同条件同序，两批结果按 job_id 一一对齐
        with self.database.session() as session:
            stmt = (
                select(ConversationModel)
                .where(
                    ConversationModel.platform == platform,
                    ConversationModel.status == "pending",
                    ConversationModel.initiator == "ai",
                    ConversationModel.retry_count < MAX_DELIVERY_RETRIES,
                )
                .order_by(
                    ConversationModel.retry_count.asc(),
                    ConversationModel.created_at.desc(),
                )
                .limit(limit)
            )
            rows = list(session.scalars(stmt).all())
        return [self._to_conversation(row) for row in rows]

    @staticmethod
    def _to_conversation(row: ConversationModel) -> Conversation:
        # AI: 与 save 的 model_dump 对称，列名即字段名；ISO 字符串与 JSON 交给 Pydantic 解析
        columns = cast(Table, ConversationModel.__table__).columns
        return Conversation.model_validate(
            {column.name: getattr(row, column.name) for column in columns}
        )

    def save(self, conversation: Conversation) -> None:
        # AI: 一岗一条会话，按主键 upsert；created_at 只在首次插入时写
        with self.database.session() as session:
            existing = self._find(session, conversation.platform, conversation.job_id)
            values = conversation.model_dump(mode="json")
            # AI: retry_count 由历史与本次结果决定，平台层给的占位 0 一律丢弃
            previous_retry_count = existing.retry_count if existing is not None else 0
            values.pop("retry_count")
            # AI: 发出去了就清零；仍 pending 且带原因说明这次尝试失败
            if conversation.status == "sent":
                retry_count = 0
            elif conversation.error is not None:
                retry_count = previous_retry_count + 1
            else:
                retry_count = previous_retry_count
            if existing is None:
                session.add(ConversationModel(**values, retry_count=retry_count))
                return
            values.pop("created_at")
            for field, value in values.items():
                setattr(existing, field, value)
            existing.retry_count = retry_count

    @staticmethod
    def _find(session: Session, platform: str, job_id: str) -> ConversationModel | None:
        # AI: 主键即业务键，get 直接命中，无需构造查询
        return session.get(ConversationModel, (platform, job_id))
