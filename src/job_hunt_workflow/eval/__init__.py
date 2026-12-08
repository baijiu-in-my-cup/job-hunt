import pathlib
from datetime import datetime

from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.schemas import EvaluationItem, JobEvaluation, Trace

from .prompt import LLMContext


class EvalService:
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

    def context(self, limit: int, platform: str, resume_dir: pathlib.Path) -> Trace:
        # AI: 简历目录是组装上下文的输入，只有这个动作读文件，所以签名里就地给出，
        # 不让 service 实例长期持有它
        started_at = datetime.now()
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        payload = LLMContext(resume_dir=resume_dir, jobs=job_list).to_dict()
        return Trace(
            domain="eval.context",
            started_at=started_at,
            ended_at=datetime.now(),
            data=payload,
        )

    def apply(self, items: list[EvaluationItem]) -> Trace:
        # AI: 投递阶段尚未实现，selected_resume 先留空
        selected_resume = ""
        started_at = datetime.now()
        evaluations = [
            JobEvaluation.model_validate(
                {**item.model_dump(), "selected_resume": selected_resume}
            )
            for item in items
        ]
        evaluated_count = self.repositories.jobs.write_evaluations(evaluations)
        trace = Trace(
            domain="eval.apply",
            started_at=started_at,
            ended_at=datetime.now(),
            data={"evaluated_count": evaluated_count},
        )
        self.repositories.traces.save(trace)
        return trace
