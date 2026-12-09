import random
import uuid
from datetime import datetime
from typing import Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Table

from .database.models import JobModel


class TimeInterval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="间隔的下界秒数",
    )
    max_seconds: float = Field(
        default=0.0,
        ge=0.0,
        description="间隔的上界秒数，必须大于等于 min_seconds",
    )

    @model_validator(mode="before")
    @classmethod
    def _accept_pair(cls, data: object) -> object:
        # AI: 命令行用 --next-page-interval 25 45 传一对值，这里统一成字段字典
        if isinstance(data, list | tuple):
            if len(data) != 2:
                raise ValueError("间隔需要两个值：最小秒数、最大秒数")
            low, high = data
            return {"min_seconds": low, "max_seconds": high}
        return data

    @model_validator(mode="after")
    def validate_range(self) -> TimeInterval:
        if self.max_seconds < self.min_seconds:
            raise ValueError("max_seconds 不能小于 min_seconds")
        return self

    def sample(self) -> float:
        return random.uniform(self.min_seconds, self.max_seconds)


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
    def from_model(cls, row: JobModel) -> Self:
        # AI: 只取业务列；评估与动作字段不在 JobPosting 中，交由 Pydantic 忽略
        columns = cast(Table, JobModel.__table__).columns
        values = {column.name: getattr(row, column.name) for column in columns}
        return cls.model_validate(values)


class Trace(BaseModel):
    id: str = Field(
        default_factory=lambda: str(uuid.uuid7()),
        description="UUID7 运行记录标识",
    )
    domain: str = Field(
        description="运行所属域，形如 boss.collect、boss.deliver、eval.apply；与具体平台绑定的命令带平台前缀"
    )
    started_at: datetime = Field(description="运行开始时间")
    ended_at: datetime | None = Field(
        default=None, description="运行结束时间；失败与中断同样写入，成败看 error"
    )
    error: str = Field(default="", description="运行失败原因，成功时为空")
    data: dict[str, object] = Field(
        default_factory=dict, description="运行数据，各阶段自行定义内容"
    )

    def __str__(self) -> str:
        # AI: 运行记录的对外形态就是 JSON，输出格式归模型自己所有，调用方直接 print
        return self.model_dump_json(indent=2)

    def end(self, error: BaseException | None = None) -> None:
        # AI: 收尾规则只此一处；KeyboardInterrupt/CancelledError 的 str() 为空，只留类型名
        self.ended_at = datetime.now()
        if error is not None:
            name = type(error).__name__
            self.error = f"{name}: {error}" if str(error) else name


# AI: LLM 响应只含判断与话术；用哪份简历属于投递阶段的配置，不进评估契约
class EvaluationItem(BaseModel):
    platform: str = Field(
        description="评估所属平台，51job 或 boss；与 job_id 共同定位岗位"
    )
    job_id: str = Field(description="被评估岗位的平台内唯一标识")
    interested: bool = Field(description="是否列入意向；true 列入，false 不列入")
    greeting_message: str = Field(
        default="", description="列入意向时生成的打招呼话术，只生成不发送"
    )

    @model_validator(mode="after")
    def validate_greeting(self) -> Self:
        # AI: 空话术建出的会话在投递时必然失败，入口拦住比事后返工便宜
        if self.interested and not self.greeting_message.strip():
            raise ValueError(
                f"interested 为真时必须给出话术：{self.platform}/{self.job_id}"
            )
        return self


class DeliveryTarget(BaseModel):
    # AI: 动作指令由 status=created 的会话派生；话术取自会话，岗位只提供页面定位信息
    platform: str = Field(description="动作所属平台，当前为 boss")
    job_id: str = Field(description="目标岗位的平台内唯一标识")
    job_url: str = Field(description="岗位详情页完整 URL，打招呼时直接导航")
    title: str = Field(description="职位名称，用于聊天页校验是否命中目标岗位")
    company_name: str = Field(description="公司名称，用于聊天页校验是否命中目标岗位")
    pending_message: str = Field(description="会话中已生成待发送的招呼话术")


ConversationStatus = Literal[
    "created", "greeted", "replied", "followed_up", "closed", "failed"
]


class ChatMessage(BaseModel):
    sender: Literal["me", "hr"] = Field(description="消息发送方，me 为本人，hr 为对方")
    content: str = Field(description="消息文本")
    created_at: datetime = Field(description="消息时间")


# AI: 不用 skipped——那个词在测试框架里指「跳过未执行」，读起来像失败
ActionStatus = Literal["succeeded", "already_done", "failed"]


class ChatResult(BaseModel):
    # AI: 动作结果用模型承载，避免调用方解包 tuple 时错位
    status: ActionStatus = Field(
        description="动作状态：succeeded 已发出 / already_done 此前已发出 / failed 失败"
    )
    messages: list[ChatMessage] = Field(description="动作后的会话消息列表")
    error: str = Field(default="", description="失败原因，成功时为空")


class Conversation(BaseModel):
    # AI: 会话是独立实体，不随岗位删除；platform + job_id 既是业务身份也是主键
    platform: str = Field(description="会话所属平台，51job 或 boss")
    job_id: str = Field(description="会话关联岗位的平台内唯一标识")
    status: ConversationStatus = Field(
        description="会话状态：created 已建未发 / greeted 已打招呼 / replied 对方已回复 / followed_up 已跟进 / closed 已结束 / failed 建立失败"
    )
    pending_message: str = Field(
        default="", description="已生成待发送的消息；发送成功后并入 messages 并清空"
    )
    error: str = Field(
        default="", description="会话建立失败原因；仅 status 为 failed 时有值"
    )
    messages: list[ChatMessage] = Field(
        default_factory=list, description="会话消息列表，当前仅记录我方发出的招呼"
    )
    created_at: datetime = Field(description="会话首次建立时间")
    updated_at: datetime = Field(description="会话最近一次变更时间")
