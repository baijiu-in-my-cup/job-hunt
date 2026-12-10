from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select, tuple_

from job_hunt.database.models import ConversationModel, JobModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import EvaluationItem


class EvaluationSummary(BaseModel):
    evaluated_count: int = Field(
        description="本次写入评估结论的岗位数，重复岗位只计一次"
    )
    created_count: int = Field(description="新建 created 会话的数量")
    discarded_count: int = Field(description="撤回 created 会话的数量")


class EvaluationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def apply(self, items: list[EvaluationItem], now: datetime) -> EvaluationSummary:
        # AI: 有意向顺手建 created 会话即待发队列；与写评估同事务，失败才不会留下两个队列都看不见的岗位
        # AI: 同批重复岗位以最后一条为准；两张表各一次 IN 查询，不逐条 get
        latest = {(item.platform, item.job_id): item for item in items}
        if not latest:
            return EvaluationSummary(
                evaluated_count=0, created_count=0, discarded_count=0
            )

        keys = list(latest)
        to_create: list[ConversationModel] = []
        to_discard: list[ConversationModel] = []
        with self.database.session() as session:
            jobs = {
                (row.platform, row.job_id): row
                for row in session.scalars(
                    select(JobModel).where(
                        tuple_(JobModel.platform, JobModel.job_id).in_(keys)
                    )
                )
            }
            missing = set(latest) - jobs.keys()
            if missing:
                detail = "、".join(
                    f"{platform}/{job_id}" for platform, job_id in sorted(missing)
                )
                raise ValueError(f"岗位不存在，无法写入评估：{detail}")

            conversations = {
                (row.platform, row.job_id): row
                for row in session.scalars(
                    select(ConversationModel).where(
                        tuple_(
                            ConversationModel.platform, ConversationModel.job_id
                        ).in_(keys)
                    )
                )
            }

            for key, item in latest.items():
                jobs[key].interested = item.interested
                conversation = conversations.get(key)
                if item.interested:
                    if conversation is None:
                        to_create.append(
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
                elif conversation is not None and conversation.status == "pending":
                    to_discard.append(conversation)

            session.add_all(to_create)
            for conversation in to_discard:
                session.delete(conversation)

        return EvaluationSummary(
            evaluated_count=len(latest),
            created_count=len(to_create),
            discarded_count=len(to_discard),
        )
