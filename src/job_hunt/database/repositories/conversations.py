from datetime import datetime

from sqlalchemy import literal_column, select, tuple_
from sqlalchemy.orm import Session

from job_hunt.database.models import ConversationModel
from job_hunt.schemas import (
    BossChatSnapshot,
    Conversation,
    EvaluationItem,
    PlatformEnum,
)

# AI: 连续失败超过这个次数就不再自动重试，避免永久失败的岗位反复消耗配额
MAX_DELIVERY_RETRIES = 3


class ConversationRepository:
    def __init__(self, db_session: Session) -> None:
        self._db_session = db_session

    def to_deliver(self, limit: int, platform: PlatformEnum) -> list[Conversation]:
        # AI: 待发队列是 AI 尚未发出、未超重试上限的会话；别人先开口的不重发
        stmt = (
            select(ConversationModel)
            .where(
                ConversationModel.platform == platform,
                ConversationModel.status == "pending",
                ConversationModel.initiator == "ai",
                ConversationModel.retry_count < MAX_DELIVERY_RETRIES,
            )
            # AI: 首次尝试排在重试之前；created_at 相同时靠插入顺序兜底，避免 SQLite 按执行计划乱序
            .order_by(
                ConversationModel.retry_count.asc(),
                ConversationModel.created_at.desc(),
                literal_column("rowid").asc(),
            )
            .limit(limit)
        )
        rows = list(self._db_session.scalars(stmt).all())
        return [Conversation.model_validate(row) for row in rows]

    def sync_evaluations(
        self, items: list[EvaluationItem], now: datetime
    ) -> tuple[int, int]:
        # AI: 有意向且尚无会话则建待发记录；撤回意向且尚未发出则删，已发出的留作历史
        if not items:
            return 0, 0
        keys = [(item.platform, item.job_id) for item in items]
        created = 0
        discarded = 0
        existing = {
            (row.platform, row.job_id): row
            for row in self._db_session.scalars(
                select(ConversationModel).where(
                    tuple_(ConversationModel.platform, ConversationModel.job_id).in_(
                        keys
                    )
                )
            )
        }
        for item in items:
            conversation = existing.get((item.platform, item.job_id))
            if item.interested and conversation is None:
                self._db_session.add(
                    ConversationModel(
                        platform=item.platform,
                        job_id=item.job_id,
                        status="pending",
                        initiator="ai",
                        retry_count=0,
                        pending_message=item.greeting_message,
                        created_at=now.isoformat(),
                        updated_at=now.isoformat(),
                    )
                )
                created += 1
            elif (
                not item.interested
                and conversation is not None
                and conversation.status == "pending"
            ):
                self._db_session.delete(conversation)
                discarded += 1
        return created, discarded

    def save(self, platform: PlatformEnum, snapshot: BossChatSnapshot) -> None:
        # AI: 快照只带会话内容，platform / created_at / retry_count 由仓储按现有记录补齐
        existing = self._db_session.get(ConversationModel, (platform, snapshot.job_id))
        # AI: 发出去了就清零；仍 pending 且带原因说明这次尝试失败
        previous_retry_count = existing.retry_count if existing is not None else 0
        if snapshot.status == "sent":
            retry_count = 0
        elif snapshot.error is not None:
            retry_count = previous_retry_count + 1
        else:
            retry_count = previous_retry_count
        # AI: 仍待发且轮得到 AI 才留着话术，其余情况视为已用掉
        pending_message = (
            existing.pending_message
            if existing is not None
            and snapshot.status == "pending"
            and snapshot.initiator == "ai"
            else ""
        )
        now = datetime.now().isoformat()
        values = snapshot.model_dump(mode="json") | {
            "platform": platform,
            "retry_count": retry_count,
            "pending_message": pending_message,
            "updated_at": now,
        }
        if existing is None:
            self._db_session.add(ConversationModel(**values, created_at=now))
            return
        for field, value in values.items():
            setattr(existing, field, value)
