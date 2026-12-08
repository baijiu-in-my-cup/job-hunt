import pathlib
from datetime import datetime

from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.prompt import LLMContext
from job_hunt_workflow.schemas import EvaluationItem, EventLog, JobEvaluation


class EvalService:
    def __init__(self, repositories: Repositories, resume_dir: pathlib.Path) -> None:
        self.repositories = repositories
        self.resume_dir = resume_dir

    def pending(self, limit: int, platform: str) -> dict[str, object]:
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        return {
            "generated_at": datetime.now().astimezone().isoformat(),
            "count": len(job_list),
            "jobs": [job.model_dump(mode="json") for job in job_list],
        }

    def context(self, limit: int, platform: str) -> dict[str, object]:
        job_list = self.repositories.jobs.pending_jobs(limit, platform)
        return LLMContext(resume_dir=self.resume_dir, jobs=job_list).decide()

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
