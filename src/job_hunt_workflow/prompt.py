import json
import pathlib
from typing import cast

from job_hunt_workflow.schemas import JobPosting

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


class ResumeContext:
    def __init__(self, resume_dir: pathlib.Path) -> None:
        paths = sorted(resume_dir.glob("*.json"))
        if len(paths) != 1:
            raise ValueError(
                f"简历目录应只有一份 JSON，当前 {len(paths)} 份：{resume_dir}"
            )
        self.name = paths[0].stem
        raw = cast(dict[str, object], json.loads(paths[0].read_text(encoding="utf-8")))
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
