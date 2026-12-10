from sqlalchemy import and_, select

from job_hunt.database.models import ConversationModel, JobModel
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import DeliveryTarget, JobPosting

# AI: 采集 upsert 不可覆盖的字段：主键与首次采集时间由历史维护，动作/评估字段由各自流程写入
UPSERT_IMMUTABLE_FIELDS = {
    "platform",
    "job_id",
    "first_seen_at",
}

# AI: 连续失败超过这个次数就不再自动重试，避免永久失败的岗位反复消耗配额
MAX_DELIVERY_RETRIES = 3


class JobRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def upsert(self, job: JobPosting) -> str:
        with self.database.session() as session:
            existing = session.get(JobModel, (job.platform, job.job_id))
            is_new = existing is None
            values = job.model_dump(mode="json", exclude=UPSERT_IMMUTABLE_FIELDS)
            if existing is None:
                session.add(
                    JobModel(
                        platform=job.platform,
                        job_id=job.job_id,
                        first_seen_at=job.first_seen_at.isoformat(),
                        **values,
                    )
                )
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
        return "new" if is_new else "updated"

    def pending_jobs(self, limit: int, platform: str = "") -> list[JobPosting]:
        with self.database.session() as session:
            stmt = (
                select(JobModel)
                .where(JobModel.interested.is_(None))
                .order_by(JobModel.first_seen_at.desc())
                .limit(limit)
            )
            if platform:
                stmt = stmt.where(JobModel.platform == platform)
            rows = list(session.scalars(stmt).all())
        return [JobPosting.from_model(row) for row in rows]

    def get_job(self, platform: str, job_id: str) -> JobPosting | None:
        with self.database.session() as session:
            row = session.get(JobModel, (platform, job_id))
            return JobPosting.from_model(row) if row is not None else None

    def pending_delivery(self, limit: int, platform: str) -> list[DeliveryTarget]:
        # AI: 待发队列是 AI 尚未发出、未超重试上限的会话；别人先开口的不重发
        with self.database.session() as session:
            stmt = (
                select(ConversationModel, JobModel)
                .join(
                    JobModel,
                    onclause=and_(
                        ConversationModel.platform == JobModel.platform,
                        ConversationModel.job_id == JobModel.job_id,
                    ),
                )
                .where(
                    ConversationModel.platform == platform,
                    ConversationModel.status == "pending",
                    ConversationModel.initiator == "ai",
                    ConversationModel.retry_count < MAX_DELIVERY_RETRIES,
                )
                # AI: 首次尝试排在重试之前，重试不会挤掉新岗位
                .order_by(
                    ConversationModel.retry_count.asc(),
                    ConversationModel.created_at.desc(),
                )
                .limit(limit)
            )
            rows = session.execute(stmt).all()
        return [
            DeliveryTarget(
                platform=conversation.platform,
                job_id=conversation.job_id,
                job_url=job.job_url,
                title=job.title,
                company_name=job.company_name,
                pending_message=conversation.pending_message,
            )
            for conversation, job in rows
        ]
