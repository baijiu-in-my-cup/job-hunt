from datetime import datetime

from pydantic import BaseModel, Field

from job_hunt.database.models import ConversationModel, JobModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import EvaluationItem


class EvaluationSummary(BaseModel):
    evaluated_count: int = Field(description="本次写入评估结论的岗位数")
    created_count: int = Field(description="新建 created 会话的数量")
    discarded_count: int = Field(description="撤回 created 会话的数量")


class EvaluationRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def apply(self, items: list[EvaluationItem], now: datetime) -> EvaluationSummary:
        # AI: 有意向顺手建 created 会话即待发队列；与写评估同事务，失败才不会留下两个队列都看不见的岗位
        created_count = 0
        discarded_count = 0
        with self.database.session() as session:
            for item in items:
                job = session.get(JobModel, (item.platform, item.job_id))
                if job is None:
                    raise ValueError(
                        f"岗位不存在，无法写入评估：{item.platform}/{item.job_id}"
                    )
                job.interested = item.interested
                conversation = session.get(
                    ConversationModel, (item.platform, item.job_id)
                )
                if item.interested:
                    if conversation is None:
                        session.add(
                            ConversationModel(
                                platform=item.platform,
                                job_id=item.job_id,
                                status="created",
                                pending_message=item.greeting_message,
                                created_at=now.isoformat(),
                                updated_at=now.isoformat(),
                            )
                        )
                        created_count += 1
                elif conversation is not None and conversation.status == "created":
                    session.delete(conversation)
                    discarded_count += 1
        return EvaluationSummary(
            evaluated_count=len(items),
            created_count=created_count,
            discarded_count=discarded_count,
        )
