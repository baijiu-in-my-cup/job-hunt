from datetime import datetime

from sqlalchemy import select

from job_hunt_workflow.database.models import JobModel
from job_hunt_workflow.database.sqlite_engine import Database
from job_hunt_workflow.schemas import DeliveryTarget, JobEvaluation, JobPosting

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
        # AI: 只取有意向且未动作的岗位；话术随目标带出，避免服务层再回查
        with self.database.session() as session:
            stmt = (
                select(JobModel)
                .where(
                    JobModel.platform == platform,
                    JobModel.interested.is_(True),
                    # AI: 失败可重试；发出去但确认失败的，靠 BOSS 会话去重挡重复投递
                    JobModel.action_state.in_(["none", "failed"]),
                )
                .order_by(JobModel.evaluated_at.desc())
                .limit(limit)
            )
            rows = list(session.scalars(stmt).all())
        return [
            DeliveryTarget(
                platform=row.platform,
                job_id=row.job_id,
                job_url=row.job_url,
                title=row.title,
                company_name=row.company_name,
                greeting_message=row.greeting_message,
            )
            for row in rows
        ]

    def mark_action(self, platform: str, job_id: str, status: str) -> None:
        with self.database.session() as session:
            job = session.get(JobModel, (platform, job_id))
            if job is None:
                raise ValueError(f"岗位不存在，无法更新动作状态：{platform}/{job_id}")
            job.action_state = status

    def write_evaluations(self, evaluations: list[JobEvaluation]) -> int:
        evaluated_at = datetime.now().astimezone().isoformat()
        with self.database.session() as session:
            for evaluation in evaluations:
                job = session.get(JobModel, (evaluation.platform, evaluation.job_id))
                if job is None:
                    raise ValueError(
                        "岗位不存在，无法写入评估："
                        f"{evaluation.platform}/{evaluation.job_id}"
                    )
                job.interested = evaluation.interested
                job.greeting_message = evaluation.greeting_message
                job.selected_resume = evaluation.selected_resume
                job.evaluated_at = evaluated_at
        return len(evaluations)
