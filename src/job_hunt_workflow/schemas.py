import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Literal, Self, cast

from pydantic import BaseModel, Field
from sqlalchemy import Table

from .database.models import JobModel

if TYPE_CHECKING:
    from .platforms.boss.raw_schemas import BossJobListItem


class JobPosting(BaseModel):
    platform: str = Field(
        default="51job",
        description="职位来源平台，51job 或 boss；与 job_id 共同构成唯一键",
    )
    job_id: str = Field(
        description="平台内职位唯一标识；51job 来自 sensorsdata.jobId，BOSS 来自 encryptJobId"
    )
    title: str = Field(description="职位名称")
    salary: str = Field(
        default="",
        description="薪资原始字符串，51job 如 2.5-3.5万，BOSS 如 15-30K·16薪，不做数值化",
    )
    area: str = Field(
        default="",
        description="工作地点，51job 为城市·行政区，BOSS 为城市·行政区·商圈",
    )
    detail_address: str = Field(
        default="",
        description="工作地址全文，BOSS 侧栏详情 .job-address 提供；51job 无此字段",
    )
    experience: str = Field(default="", description="经验要求原始字符串，如 1-3年")
    degree: str = Field(default="", description="学历要求原始字符串，如 本科")
    company_id: str = Field(default="", description="公司唯一标识")
    company_name: str = Field(default="", description="公司名称")
    company_nature: str = Field(
        default="", description="公司性质，如 民营/外资（欧美）/国企"
    )
    company_size: str = Field(default="", description="公司规模，如 1000-5000人")
    publish_time: str | None = Field(
        default=None,
        description="职位发布时间，51job 来自 sensorsdata.jobTime；BOSS 无此字段，为 None",
    )
    job_rank: str = Field(default="", description="职位在搜索结果中的排名序号")
    job_url: str = Field(default="", description="职位详情页完整 URL")
    company_url: str = Field(default="", description="公司主页完整 URL")
    description: str = Field(
        default="",
        description="职位描述全文；BOSS 从列表侧栏 .job-detail-body p.desc 提取",
    )
    first_seen_at: datetime = Field(
        description="首次采集到该职位的时间，upsert 时不更新"
    )
    last_seen_at: datetime = Field(
        description="最近一次采集到该职位的时间，每次 upsert 更新"
    )
    collected_from: str = Field(default="", description="采集来源 URL（含页码）")
    job_update_time: str = Field(
        default="",
        description="页面/岗位更新时间，BOSS 来自 JSON-LD upDate 或 meta updated_time",
    )
    job_update_time_source: str = Field(
        default="", description="更新时间来源标识，如 jsonld.upDate / meta.updated_time"
    )
    hr_active_status: str = Field(
        default="", description="HR 活跃状态，如 刚刚活跃；仅 BOSS 提供"
    )
    hr_name: str = Field(default="", description="HR 姓名；仅 BOSS 提供")
    job_tags: list[str] = Field(
        default_factory=list,
        description="职位标签原始列表，BOSS 包含经验/学历/技能混排标签",
    )
    raw_context: dict[str, object] = Field(
        default_factory=dict,
        description="平台原始上下文，如 BOSS securityId/lid，仅用于当前会话动作",
    )

    @classmethod
    def form_boss(cls, data: BossJobListItem, collected_from: str) -> Self:
        if not data.encrypt_job_id:
            raise ValueError("BOSS 岗位缺少 encrypt_job_id")

        area_parts = [data.city_name, data.area_district, data.business_district]
        area = "·".join(part for part in area_parts if part)
        company_url = (
            f"https://www.zhipin.com/gongsi/{data.encrypt_brand_id}.html"
            if data.encrypt_brand_id
            else ""
        )
        collected_at = datetime.now()

        return cls(
            platform="boss",
            job_id=data.encrypt_job_id,
            title=data.job_name,
            salary=data.salary_desc,
            area=area,
            experience=data.job_experience,
            degree=data.job_degree,
            company_id=data.encrypt_brand_id,
            company_name=data.brand_name,
            company_nature=data.brand_stage_name,
            company_size=data.brand_scale_name,
            publish_time=None,
            job_rank=str(data.item_id),
            job_url=f"https://www.zhipin.com/job_detail/{data.encrypt_job_id}.html",
            company_url=company_url,
            description="",
            first_seen_at=collected_at,
            last_seen_at=collected_at,
            collected_from=collected_from,
            hr_name=data.boss_name,
            job_tags=list(data.job_labels),
            # AI: raw_context 沿用 v0 的 camelCase 键，供后续打招呼动作直接读取
            raw_context={
                "securityId": data.security_id,
                "lid": data.lid,
                "itemId": data.item_id,
                "bossOnline": data.boss_online,
            },
        )

    @classmethod
    def form_orm(cls, row: JobModel) -> Self:
        # AI: 只取业务列；评估与动作字段不在 JobPosting 中，交由 Pydantic 忽略
        columns = cast(Table, JobModel.__table__).columns
        values = {column.name: getattr(row, column.name) for column in columns}
        return cls.model_validate(values)


class EventLog(BaseModel):
    id: str = Field(
        default_factory=lambda: str(uuid.uuid7()),
        description="UUID7 运行记录标识",
    )
    event_type: str = Field(
        description="运行类型，形如 boss.collect、boss.deliver、eval.apply；与具体平台绑定的命令带平台前缀"
    )
    started_at: datetime = Field(description="运行开始时间")
    finished_at: datetime | None = Field(default=None, description="运行结束时间")
    error: str = Field(default="", description="运行失败原因，成功时为空")
    data: dict[str, object] = Field(
        default_factory=dict, description="运行数据，各阶段自行定义内容"
    )

    def __str__(self) -> str:
        # AI: 运行记录的对外形态就是 JSON，输出格式归模型自己所有，调用方直接 print
        return self.model_dump_json(indent=2)


# AI: LLM 响应只含判断所需字段；selected_resume 是写库配置，不暴露给模型
class EvaluationItem(BaseModel):
    platform: str = Field(
        description="评估所属平台，51job 或 boss；与 job_id 共同定位岗位"
    )
    job_id: str = Field(description="被评估岗位的平台内唯一标识")
    interested: bool = Field(description="是否列入意向；true 列入，false 不列入")
    greeting_message: str = Field(
        default="", description="列入意向时生成的打招呼话术，只生成不发送"
    )


class JobEvaluation(EvaluationItem):
    selected_resume: str = Field(
        default="",
        description="当前使用的简历名称；投递阶段未实现，评估阶段留空",
    )


class DeliveryTarget(BaseModel):
    platform: str = Field(description="动作所属平台，当前为 boss")
    job_id: str = Field(description="目标岗位的平台内唯一标识")
    job_url: str = Field(description="岗位详情页完整 URL，打招呼时直接导航")
    title: str = Field(description="职位名称，用于聊天页校验是否命中目标岗位")
    company_name: str = Field(description="公司名称，用于聊天页校验是否命中目标岗位")
    greeting_message: str = Field(description="由评估结果生成的打招呼话术")


ConversationStatus = Literal[
    "created", "greeted", "replied", "followed_up", "closed", "failed"
]


class ChatMessage(BaseModel):
    sender: Literal["me", "hr"] = Field(description="消息发送方，me 为本人，hr 为对方")
    content: str = Field(description="消息文本")
    created_at: datetime = Field(description="消息时间")


ActionStatus = Literal["succeeded", "skipped", "failed"]


class ChatResult(BaseModel):
    # AI: 动作结果用模型承载，避免调用方解包 tuple 时错位
    status: ActionStatus = Field(
        description="动作状态：succeeded 已发出 / skipped 此前已发出 / failed 失败"
    )
    messages: list[ChatMessage] = Field(description="动作后的会话消息列表")


class Conversation(BaseModel):
    id: str = Field(
        default_factory=lambda: str(uuid.uuid7()),
        description="UUID7 会话记录标识",
    )
    platform: str = Field(description="会话所属平台，51job 或 boss")
    job_id: str = Field(description="会话目标岗位的平台内唯一标识")
    action_type: Literal["chat", "apply"] = Field(
        description="动作类型：chat 为发起聊天，apply 为投递简历"
    )
    status: ConversationStatus = Field(
        description="会话状态：created 已建未发 / greeted 已打招呼 / replied 对方已回复 / followed_up 已跟进 / closed 已结束 / failed 建立失败"
    )
    attempted_at: datetime | None = Field(
        default=None, description="开始执行动作的时间"
    )
    finished_at: datetime | None = Field(default=None, description="动作结束时间")
    decision_reason: str = Field(default="", description="AI 决策理由摘要")
    message: str = Field(default="", description="发送给 HR 的招呼话术")
    external_ref: str = Field(default="", description="平台侧动作回执标识")
    error: str = Field(default="", description="会话建立失败原因")
    messages: list[ChatMessage] = Field(
        default_factory=list, description="会话消息列表，当前仅记录我方发出的招呼"
    )
    created_at: datetime = Field(description="会话记录创建时间")
