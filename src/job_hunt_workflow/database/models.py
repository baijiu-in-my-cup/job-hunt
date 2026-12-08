import uuid

from sqlalchemy import JSON, Boolean, ForeignKeyConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .sqlite_engine import MappedBase


class JobModel(MappedBase):
    __tablename__ = "jobs"

    platform: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        comment="采集平台标识，51job 或 boss；与 job_id 共同构成复合主键",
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
    job_url: Mapped[str] = mapped_column(
        String(256), nullable=False, default="", comment="职位详情页完整 URL"
    )
    company_url: Mapped[str] = mapped_column(
        String(256), nullable=False, default="", comment="公司主页完整 URL"
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        comment="职位描述全文；BOSS 从列表侧栏 .job-detail-body p.desc 提取",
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
    action_state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="none",
        comment="岗位会话状态：none 未处理，其余为 conversations.status 的取值",
    )
    # AI: 评估字段与岗位同表；interested 用三态区分未评估/有意向/无意向
    interested: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        comment="是否列入意向；NULL 未评估 / 1 有意向 / 0 无意向",
    )
    greeting_message: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="列入意向时由 LLM 生成的打招呼话术"
    )
    selected_resume: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="",
        comment="阶段一选中的简历名称；51job 投递时即投递用的简历",
    )
    evaluated_at: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="评估写入时间，ISO 字符串，由 apply 自动生成"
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
        comment="运行所属域，形如 boss.collect、boss.deliver、eval.apply；与具体平台绑定的命令带平台前缀",
    )
    started_at: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="运行开始时间，ISO 字符串"
    )
    ended_at: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="运行结束时间，ISO 字符串；失败与中断同样写入，成败看 error",
    )
    error: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="运行失败原因，成功时为空"
    )
    data: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict, comment="运行数据，各阶段自行定义内容"
    )


class ConversationModel(MappedBase):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["platform", "job_id"],
            ["jobs.platform", "jobs.job_id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid7()),
        comment="UUID7 动作记录标识",
    )
    platform: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="动作所属平台，51job 或 boss"
    )
    job_id: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="动作目标岗位的平台内唯一标识"
    )
    action_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="动作类型：chat 为发起聊天，apply 为投递简历",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="会话状态：created/greeted/replied/followed_up/closed/failed",
    )
    action_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="本次动作结果：succeeded/already_done/failed；与 status 是两个维度",
    )
    attempted_at: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="开始执行动作的时间，ISO 字符串"
    )
    ended_at: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="动作结束时间，ISO 字符串；失败同样写入"
    )
    decision_reason: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="AI 决策理由摘要"
    )
    message: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="发送给 HR 或投递时附带的文本"
    )
    external_ref: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="平台侧动作回执标识"
    )
    error: Mapped[str] = mapped_column(
        Text, nullable=False, default="", comment="动作失败原因"
    )
    messages: Mapped[list[dict[str, object]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="会话消息列表，每条含 sender/content/created_at；当前仅记录我方发出的招呼",
    )
    created_at: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="会话记录创建时间，ISO 字符串"
    )
