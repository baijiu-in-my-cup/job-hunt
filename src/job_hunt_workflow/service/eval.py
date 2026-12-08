import pathlib
from datetime import datetime

from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.prompt import LLMContext
from job_hunt_workflow.schemas import EvaluationItem, EventLog, JobEvaluation

# TODO：我觉得eval 与平台与浏览器都无关，prompt 似乎需要收紧和当前模块 以更好的模式组织起来


class EvalService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    def pending(self, limit: int, platform: str, event_type: str) -> EventLog:
        # AI: 只读动作也产一条 EventLog，让所有命令的 stdout 同构；但它不写 events 表，
        # 查询不是一次运行，落库只会污染运行历史
        started_at = datetime.now()
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        return EventLog(
            event_type=event_type,
            started_at=started_at,
            finished_at=datetime.now(),
            data={
                "count": len(job_list),
                "jobs": [job.model_dump(mode="json") for job in job_list],
            },
        )

    def context(
        self, limit: int, platform: str, resume_dir: pathlib.Path, event_type: str
    ) -> EventLog:
        # AI: 简历目录是组装上下文的输入，只有这个动作读文件，所以签名里就地给出，
        # 不让 service 实例长期持有它
        started_at = datetime.now()
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        payload = LLMContext(resume_dir=resume_dir, jobs=job_list).to_dict()
        return EventLog(
            event_type=event_type,
            started_at=started_at,
            finished_at=datetime.now(),
            data=payload,
        )

    def apply(self, items: list[EvaluationItem], event_type: str) -> EventLog:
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
        event = EventLog(
            event_type=event_type,
            started_at=started_at,
            finished_at=datetime.now(),
            data={"evaluated_count": evaluated_count},
        )
        self.repositories.events.save(event)
        return event
