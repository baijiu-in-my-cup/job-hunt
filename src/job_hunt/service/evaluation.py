import json
import pathlib
from datetime import datetime
from typing import cast

from pydantic import BaseModel, Field

from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import (
    EvaluationItem,
    JobPosting,
    PlatformEnum,
    Trace,
)

JOB_CONTEXT_FIELDS = {
    "platform",
    "job_id",
    "title",
    "salary",
    "area",
    "experience",
    "degree",
    "company_name",
    "company_nature",
    "company_size",
    "description",
    "detail_address",
    "hr_name",
    "hr_active_status",
    "job_tags",
    "job_url",
}
DROP_KEYS = {
    # AI: phone 与 email 是不发给模型的个人信息；__metadata 是模板样式，对评估无意义
    "phone",
    "email",
    "__metadata",
}


class ResumeContext:
    def __init__(self, resume_dir: pathlib.Path) -> None:
        # AI: 目录允许多份简历并存，取最新一份；修改时间相同时按文件名兜底，结果不随文件系统而变
        paths = list(resume_dir.glob("*.json"))
        if not paths:
            raise ValueError(f"简历目录没有 JSON：{resume_dir}")
        latest = max(paths, key=lambda path: (path.stat().st_mtime, path.name))
        self.name = latest.stem
        raw = cast(dict[str, object], json.loads(latest.read_text(encoding="utf-8")))
        self.data = cast(dict[str, object], self._clean(raw))

    def to_dict(self) -> dict[str, object]:
        return self.data

    @staticmethod
    def _is_empty(value: object) -> bool:
        # AI: 模板残留的空串/空数组/空对象会稀释上下文，统一在清洗时剔除；0 与 False 是有效值需保留
        return value is None or value == "" or value == [] or value == {}

    @staticmethod
    def _clean(value: object) -> object:
        if isinstance(value, dict):
            result: dict[str, object] = {}
            for key, item in value.items():
                if key in DROP_KEYS:
                    continue
                cleaned = ResumeContext._clean(item)
                if not ResumeContext._is_empty(cleaned):
                    result[key] = cleaned
            return result
        if isinstance(value, list):
            result_list: list[object] = []
            for raw in value:
                cleaned = ResumeContext._clean(raw)
                if not ResumeContext._is_empty(cleaned):
                    result_list.append(cleaned)
            return result_list
        return value


class LLMContext:
    def __init__(self, resume_dir: pathlib.Path, jobs: list[JobPosting]) -> None:
        self.resume_dir = resume_dir
        self.jobs = jobs

    def to_dict(self) -> dict[str, object]:
        resume = ResumeContext(resume_dir=self.resume_dir)
        return {
            "resume": resume.to_dict(),
            "jobs": [
                job.model_dump(mode="json", include=JOB_CONTEXT_FIELDS)
                for job in self.jobs
            ],
        }


class EvaluationSummary(BaseModel):
    evaluated_count: int = Field(
        description="本次写入评估结论的岗位数，重复岗位只计一次"
    )
    created_count: int = Field(description="新建待发会话的数量")
    discarded_count: int = Field(description="撤回待发会话的数量")


class EvaluationService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def contextualize(
        self, limit: int, platform: PlatformEnum | None, resume_dir: pathlib.Path
    ) -> Trace:
        # AI: 只有这个动作读文件，故简历目录就地传参，不让 service 实例长期持有
        started_at = datetime.now()
        with self.database.session() as db_session:
            job_list = Repositories(db_session).jobs.pending_jobs(limit, platform)
        payload = LLMContext(resume_dir=resume_dir, jobs=job_list).to_dict()
        return Trace(
            domain="eval.context",
            started_at=started_at,
            ended_at=datetime.now(),
            data=payload,
        )

    def apply(self, items: list[EvaluationItem]) -> Trace:
        started_at = datetime.now()
        # AI: 同批重复岗位以最后一条为准；去重只为防主键冲突，写入顺序本身已是后者覆盖前者
        selected = list({(item.platform, item.job_id): item for item in items}.values())
        # AI: 写结论、增删会话、留痕必须一起生效，中间失败会让岗位停在「已评估未入队」
        with self.database.session() as db_session:
            repositories = Repositories(db_session)
            repositories.jobs.apply_evaluations(selected)
            created, discarded = repositories.conversations.sync_evaluations(
                selected, started_at
            )
            trace = Trace(
                domain="eval.apply",
                started_at=started_at,
                ended_at=datetime.now(),
                data=EvaluationSummary(
                    evaluated_count=len(selected),
                    created_count=created,
                    discarded_count=discarded,
                ).model_dump(),
            )
            repositories.traces.save(trace)
        return trace
