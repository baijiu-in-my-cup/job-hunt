import uuid

from sqlalchemy import JSON, Boolean, String, Text, TypeDecorator
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column

from job_hunt.schemas import PlatformEnum

from .sqlite_engine import MappedBase


class PlatformType(TypeDecorator[PlatformEnum]):
    # AI: SQLAlchemy 的 Enum 默认按成员名存 'BOSS'，与库里 'boss' 不兼容；这里显式按 value 存取
    impl = String(32)
    cache_ok = True

    def process_bind_param(
        self, value: PlatformEnum | str | None, dialect: Dialect
    ) -> str | None:
        if value is None:
            return None
        return PlatformEnum(value).value

    def process_result_value(
        self, value: str | None, dialect: Dialect
    ) -> PlatformEnum | None:
        if value is None:
            return None
        return PlatformEnum(value)


class JobModel(MappedBase):
    __tablename__ = "jobs"

    platform: Mapped[PlatformEnum] = mapped_column(
        PlatformType(),
        primary_key=True,
        comment="采集平台标识；与 job_id 共同构成复合主键",
    )
    job_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        comment="平台内职位唯一标识；51job 来自 sensorsdata.jobId，BOSS 来自 encryptJobId",
    )
    title: Mapped[str] = mapped_column(
        String(128), nullable=False, default="", comment="职位名称"
    )
    salary: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="",
        comment="薪资原始字符串，51job 如 2.5-3.5万，BOSS 如 15-30K·16薪，不做数值化",
    )
    area: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="",
        comment="工作地点，51job 为城市·行政区，BOSS 为城市·行政区·商圈",
    )
    detail_address: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        default="",
        comment="工作地址全文，BOSS 侧栏详情 .job-address 提供；51job 无此字段",
    )
    experience: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="经验要求原始字符串，如 1-3年"
    )
    degree: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", comment="学历要求原始字符串，如 本科"
    )
    company_id: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="公司唯一标识"
    )
    company_name: Mapped[str] = mapped_column(
        String(128), nullable=False, default="", comment="公司名称"
    )
    company_nature: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="",
        comment="公司性质，如 民营/外资（欧美）/国企",
    )
    company_size: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="公司规模，如 1000-5000人"
    )
    publish_time: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="职位发布时间，51job 来自 sensorsdata.jobTime；BOSS 无此字段，留空",
    )
    job_rank: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", comment="职位在搜索结果中的排名序号"
    )
    job_url: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        default=None,
        comment="职位详情页完整 URL；缺失为 NULL",
    )
    company_url: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        default=None,
        comment="公司主页完整 URL；缺失为 NULL",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
        comment="职位描述全文；BOSS 从列表侧栏 .job-detail-body p.desc 提取，缺失为 NULL",
    )
    first_seen_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="首次采集到该职位的时间，ISO 字符串；upsert 时不更新",
    )
    last_seen_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="最近一次采集到该职位的时间，ISO 字符串；每次 upsert 更新",
    )
    collected_from: Mapped[str] = mapped_column(
        String(256), nullable=False, default="", comment="采集来源 URL（含页码）"
    )
    job_update_time: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="",
        comment="页面/岗位更新时间，BOSS 来自 JSON-LD upDate 或 meta updated_time",
    )
    job_update_time_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="",
        comment="更新时间来源标识，如 jsonld.upDate / meta.updated_time",
    )
    hr_active_status: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="",
        comment="HR 活跃状态，如 刚刚活跃；仅 BOSS 提供",
    )
    hr_name: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="HR 姓名；仅 BOSS 提供"
    )
    job_tags: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="职位标签原始列表，BOSS 包含经验/学历/技能混排标签",
    )
    raw_context: Mapped[dict[str, object]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
        comment="平台原始上下文，如 BOSS securityId/lid，仅用于当前会话动作",
    )
    # AI: 岗位只留评估结论；话术与动作状态归会话，同一事实不两处写
    interested: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        comment="是否列入意向；NULL 未评估 / 1 有意向 / 0 无意向",
    )


class TraceModel(MappedBase):
    __tablename__ = "traces"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid7()),
        comment="UUID7 运行记录标识",
    )
    domain: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="运行所属域，形如 collect.boss、collect.job51、deliver.boss、eval.apply、eval.context；动作在前，eval 本身即动作",
    )
    started_at: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="运行开始时间，ISO 字符串"
    )
    ended_at: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="运行结束时间，ISO 字符串；失败与中断同样写入，成败看 error",
    )
    error: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="运行失败原因，成功时为 NULL"
    )
    data: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict, comment="运行数据，各阶段自行定义内容"
    )


class ConversationModel(MappedBase):
    __tablename__ = "conversations"
    # AI: 复合主键即业务身份，一岗一条；不设外键，岗位删除后会话仍留存

    platform: Mapped[PlatformEnum] = mapped_column(
        PlatformType(),
        primary_key=True,
        comment="会话所属平台",
    )
    job_id: Mapped[str] = mapped_column(
        String(64), primary_key=True, comment="会话关联岗位的平台内唯一标识"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="会话状态：pending/sent",
    )
    initiator: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="ai",
        comment="会话发起方：ai/human/hr，与 status 正交，AI 后续介入不改变",
    )
    retry_count: Mapped[int] = mapped_column(
        nullable=False,
        default=0,
        comment="连续失败次数，成功清零；达到上限后不再自动入队",
    )
    pending_message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        comment="已生成待发送的消息；发送成功后并入 messages 并清空",
    )
    error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="最近一次尝试的失败原因，成功时为 NULL",
    )
    messages: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="会话消息列表，每条含 sender/content/created_at；含我方与 HR 的文本消息",
    )
    created_at: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="会话首次建立时间，ISO 字符串"
    )
    updated_at: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="会话最近一次变更时间，ISO 字符串"
    )
