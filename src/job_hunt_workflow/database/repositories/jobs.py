from sqlalchemy import and_, select

from job_hunt_workflow.database.models import ConversationModel, JobModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import DeliveryTarget, EvaluationItem, JobPosting

# AI: 采集 upsert 不可覆盖的字段：主键与首次采集时间由历史维护，动作/评估字段由各自流程写入
UPSERT_IMMUTABLE_FIELDS = {
    "platform",
    "job_id",
    "first_seen_at",
}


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
        # AI: 待发队列就是 status=created 的会话；岗位只补页面定位字段，
        # AI: join 不到说明岗位已被删，这种会话发不了，自然排除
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
                    ConversationModel.status == "created",
                )
                .order_by(ConversationModel.created_at.desc())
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

    def write_evaluations(self, evaluations: list[EvaluationItem]) -> int:
        with self.database.session() as session:
            for evaluation in evaluations:
                job = session.get(JobModel, (evaluation.platform, evaluation.job_id))
                if job is None:
                    raise ValueError(
                        "岗位不存在，无法写入评估："
                        f"{evaluation.platform}/{evaluation.job_id}"
                    )
                job.interested = evaluation.interested
        return len(evaluations)
