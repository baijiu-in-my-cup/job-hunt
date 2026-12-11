from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from job_hunt.database.models import JobModel
from job_hunt.schemas import EvaluationItem, JobPosting, PlatformEnum

# AI: 采集 upsert 不可覆盖的字段：主键与首次采集时间由历史维护，动作/评估字段由各自流程写入
UPSERT_IMMUTABLE_FIELDS = {
    "platform",
    "job_id",
    "first_seen_at",
}


class JobRepository:
    def __init__(self, db_session: Session) -> None:
        self._db_session = db_session

    def upsert(self, job: JobPosting) -> str:
        existing = self._db_session.get(JobModel, (job.platform, job.job_id))
        is_new = existing is None
        values = job.model_dump(mode="json", exclude=UPSERT_IMMUTABLE_FIELDS)
        if existing is None:
            self._db_session.add(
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

    def pending_jobs(
        self, limit: int, platform: PlatformEnum | None = None
    ) -> list[JobPosting]:
        stmt = (
            select(JobModel)
            .where(JobModel.interested.is_(None))
            .order_by(JobModel.first_seen_at.desc())
            .limit(limit)
        )
        if platform is not None:
            stmt = stmt.where(JobModel.platform == platform)
        rows = list(self._db_session.scalars(stmt).all())
        return [JobPosting.model_validate(row) for row in rows]

    def get_job(self, platform: PlatformEnum, job_id: str) -> JobPosting | None:
        row = self._db_session.get(JobModel, (platform, job_id))
        return JobPosting.model_validate(row) if row is not None else None

    def get_jobs(
        self, *, platform: PlatformEnum, job_ids: list[str]
    ) -> list[JobPosting]:
        # AI: 批量取，缺号不报错；查不到的 id 由调用方自己判断是否需要
        if not job_ids:
            return []
        stmt = select(JobModel).where(
            JobModel.platform == platform,
            JobModel.job_id.in_(job_ids),
        )
        rows = self._db_session.scalars(stmt).all()
        return [JobPosting.model_validate(row) for row in rows]

    def apply_evaluations(self, items: list[EvaluationItem]) -> None:
        # AI: 评估结论落在 jobs.interested；缺号说明结果对不上采集记录，宁可整批失败也不写半截
        if not items:
            return
        keys = [(item.platform, item.job_id) for item in items]
        rows = {
            (row.platform, row.job_id): row
            for row in self._db_session.scalars(
                select(JobModel).where(
                    tuple_(JobModel.platform, JobModel.job_id).in_(keys)
                )
            )
        }
        missing = set(keys) - rows.keys()
        if missing:
            detail = "、".join(
                f"{platform}/{job_id}" for platform, job_id in sorted(missing)
            )
            raise ValueError(f"岗位不存在，无法写入评估：{detail}")
        for item in items:
            rows[(item.platform, item.job_id)].interested = item.interested
