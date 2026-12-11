import json
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_hunt.schemas import JobPosting


# AI: sensorsdata 是卡片属性里的 JSON，字段名与平台一致、不重命名；值全部为字符串
class Job51CardData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    job_id: str = Field(alias="jobId", description="岗位唯一标识")
    job_title: str = Field(alias="jobTitle", description="岗位名称")
    job_salary: str = Field(default="", alias="jobSalary", description="薪资原始字符串")
    job_area: str = Field(default="", alias="jobArea", description="城市·行政区")
    job_year: str = Field(default="", alias="jobYear", description="经验要求")
    job_degree: str = Field(default="", alias="jobDegree", description="学历要求")
    company_id: str = Field(
        default="", alias="companyId", description="公司标识，纯数字或加密串"
    )
    job_time: str = Field(alias="jobTime", description="精确到秒的发布时间")
    page_num: str = Field(default="", alias="pageNum", description="所在页码")
    job_rank: str = Field(default="", alias="jobRank", description="搜索结果排名")

    @classmethod
    def parse(cls, raw: str) -> Job51CardData:
        # AI: 属性缺失或结构不符都要抛，不静默跳过坏卡片；上游统一转成可读错误
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"job51 sensorsdata 不是合法 JSON：{exc}") from exc
        try:
            return cls.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(f"job51 sensorsdata 字段不符：{exc}") from exc

    def to_job_posting(
        self,
        *,
        job_url: str | None,
        company_url: str | None,
        company_name: str,
        company_nature: str,
        company_size: str,
        description: str | None,
        collected_from: str,
    ) -> JobPosting:
        collected_at = datetime.now()
        return JobPosting(
            platform="job51",
            job_id=self.job_id,
            title=self.job_title,
            salary=self.job_salary,
            area=self.job_area,
            experience=self.job_year,
            degree=self.job_degree,
            company_id=self.company_id,
            company_name=company_name,
            company_nature=company_nature,
            company_size=company_size,
            publish_time=self.job_time,
            job_rank=self.job_rank,
            job_url=job_url,
            company_url=company_url,
            description=description,
            first_seen_at=collected_at,
            last_seen_at=collected_at,
            collected_from=collected_from,
        )
