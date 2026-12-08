import json
import pathlib
from datetime import datetime
from typing import cast

from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.schemas import (
    Conversation,
    EvaluationItem,
    JobPosting,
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
        # AI: 目录里允许多份简历（版本并存），取修改时间最新的一份；一份都没有才报错。
        # AI: 修改时间相同时按文件名兜底，避免同一次拷贝进来的文件选中结果随文件系统而变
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


class EvaluationService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    def pending(self, limit: int, platform: str) -> Trace:
        # AI: 只读动作也产一条 Trace，让所有命令的 stdout 同构；但它不写 traces 表，
        # 查询不是一次运行，落库只会污染运行历史
        started_at = datetime.now()
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        return Trace(
            domain="eval.pending",
            started_at=started_at,
            ended_at=datetime.now(),
            data={
                "count": len(job_list),
                "jobs": [job.model_dump(mode="json") for job in job_list],
            },
        )

    def contextualize(
        self, limit: int, platform: str, resume_dir: pathlib.Path
    ) -> Trace:
        # AI: 简历目录是组装上下文的输入，只有这个动作读文件，所以签名里就地给出，
        # 不让 service 实例长期持有它
        started_at = datetime.now()
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        payload = LLMContext(resume_dir=resume_dir, jobs=job_list).to_dict()
        return Trace(
            domain="eval.contextualize",
            started_at=started_at,
            ended_at=datetime.now(),
            data=payload,
        )

    def apply(self, items: list[EvaluationItem]) -> Trace:
        # AI: 评估结论落岗位，有意向的顺手建 status=created 的会话——会话就是待发队列，
        # AI: 投递阶段不必回读岗位表
        started_at = datetime.now()
        evaluated_count = self.repositories.jobs.write_evaluations(items)
        created_count = 0
        discarded_count = 0
        for item in items:
            if not item.interested:
                if self.repositories.conversations.discard_pending(
                    item.platform, item.job_id
                ):
                    discarded_count += 1
                continue
            conversation = Conversation(
                platform=item.platform,
                job_id=item.job_id,
                status="created",
                pending_message=item.greeting_message,
                created_at=started_at,
                updated_at=started_at,
            )
            if self.repositories.conversations.create_if_absent(conversation):
                created_count += 1
        trace = Trace(
            domain="eval.apply",
            started_at=started_at,
            ended_at=datetime.now(),
            data={
                "evaluated_count": evaluated_count,
                "created_count": created_count,
                "discarded_count": discarded_count,
            },
        )
        self.repositories.traces.save(trace)
        return trace
