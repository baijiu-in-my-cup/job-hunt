from datetime import datetime
from typing import Literal

from pydantic import AliasGenerator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from job_hunt.schemas import JobPosting


class BossRawModel(BaseModel):
    # AI: API 返回 camelCase，Python 侧保留 snake_case；只做字段名映射，不重命名业务概念
    model_config = ConfigDict(
        alias_generator=AliasGenerator(alias=to_camel),
        populate_by_name=True,
    )


class BossGps(BossRawModel):
    longitude: float = Field(description="岗位坐标经度")
    latitude: float = Field(description="岗位坐标纬度")


class BossJobListItem(BossRawModel):
    security_id: str = Field(description="岗位动作使用的加密安全标识")
    boss_avatar: str = Field(description="招聘者头像 URL")
    boss_cert: int = Field(description="招聘者认证等级")
    encrypt_boss_id: str = Field(description="招聘者加密标识")
    boss_name: str = Field(description="招聘者姓名")
    boss_title: str = Field(description="招聘者职位称谓")
    gold_hunter: int = Field(description="是否猎头标识")
    boss_online: bool = Field(description="招聘者当前是否在线")
    encrypt_job_id: str = Field(description="岗位加密标识，作为 BOSS 岗位唯一键")
    expect_id: int = Field(description="当前求职者期望职位标识")
    job_name: str = Field(description="岗位名称")
    lid: str = Field(description="本次搜索结果中的列表上下文标识")
    salary_desc: str = Field(description="薪资原始描述")
    job_labels: list[str] = Field(description="岗位标签，经验、学历与技能混排")
    job_valid_status: int = Field(description="岗位有效状态")
    icon_word: str | None = Field(
        default=None, description="岗位图标文案，样本中为 null"
    )
    skills: list[str] = Field(description="岗位技能标签列表")
    job_experience: str = Field(description="经验要求原始描述")
    days_per_week_desc: str = Field(description="每周到岗天数描述，样本中为空字符串")
    least_month_desc: str = Field(description="最低任职月数描述，样本中为空字符串")
    job_degree: str = Field(description="学历要求原始描述")
    city_name: str = Field(description="城市名称")
    area_district: str = Field(description="行政区名称")
    business_district: str = Field(description="商圈名称")
    job_type: int = Field(description="岗位类型编码")
    proxy_job: int = Field(description="代理岗位标识")
    proxy_type: int = Field(description="代理类型编码")
    anonymous: int = Field(description="匿名岗位标识")
    outland: int = Field(description="海外岗位标识")
    optimal: int = Field(description="优选岗位标识")
    icon_flag_list: list[str] = Field(description="岗位名称后的图标标识列表")
    item_id: int = Field(description="岗位在当前搜索结果中的序号")
    city: int = Field(description="城市编码")
    is_shield: int = Field(description="是否屏蔽标识")
    ats_direct_post: bool = Field(description="是否 ATS 直投岗位")
    gps: BossGps | None = Field(default=None, description="岗位坐标")
    after_name_icons: list[str] = Field(description="岗位名称后的图标列表")
    before_name_icons: list[str] = Field(description="岗位名称前的图标列表")
    encrypt_brand_id: str = Field(description="公司加密标识")
    brand_name: str = Field(description="公司名称")
    brand_logo: str = Field(description="公司 Logo URL")
    brand_stage_name: str = Field(description="公司融资阶段描述")
    brand_industry: str = Field(description="公司行业描述")
    brand_scale_name: str = Field(description="公司规模描述")
    welfare_list: list[str] = Field(description="公司福利标签列表")
    industry: int = Field(description="行业编码")
    contact: bool = Field(description="是否已联系标识")
    show_top_position: bool = Field(description="是否置顶岗位标识")

    def to_job_posting(self, *, collected_from: str) -> JobPosting:
        # AI: 转换含 URL 模板等平台知识，放平台侧，schemas 就不必反向依赖 platforms
        if not self.encrypt_job_id:
            raise ValueError("BOSS 岗位缺少 encrypt_job_id")

        area_parts = [self.city_name, self.area_district, self.business_district]
        area = "·".join(part for part in area_parts if part)
        company_url = (
            f"https://www.zhipin.com/gongsi/{self.encrypt_brand_id}.html"
            if self.encrypt_brand_id
            else ""
        )
        collected_at = datetime.now()

        return JobPosting(
            platform="boss",
            job_id=self.encrypt_job_id,
            title=self.job_name,
            salary=self.salary_desc,
            area=area,
            experience=self.job_experience,
            degree=self.job_degree,
            company_id=self.encrypt_brand_id,
            company_name=self.brand_name,
            company_nature=self.brand_stage_name,
            company_size=self.brand_scale_name,
            publish_time=None,
            job_rank=str(self.item_id),
            job_url=f"https://www.zhipin.com/job_detail/{self.encrypt_job_id}.html",
            company_url=company_url,
            description="",
            first_seen_at=collected_at,
            last_seen_at=collected_at,
            collected_from=collected_from,
            hr_name=self.boss_name,
            job_tags=list(self.job_labels),
            # AI: raw_context 沿用 API 的 camelCase 键，供打招呼动作直接读取
            raw_context={
                "securityId": self.security_id,
                "lid": self.lid,
                "itemId": self.item_id,
                "bossOnline": self.boss_online,
            },
        )


class BossZpData(BossRawModel):
    has_more: bool = Field(description="是否还有更多岗位")
    job_list: list[BossJobListItem] = Field(description="岗位列表")
    response_type: int = Field(alias="type", description="响应数据类型")
    lid: str = Field(description="响应列表上下文标识")


class BossJobListResponse(BossRawModel):
    code: int = Field(description="业务状态码")
    message: str = Field(description="业务状态描述")
    zp_data: BossZpData = Field(description="岗位列表数据")


class BossChatTextBody(BossRawModel):
    content: str = Field(description="文本消息正文")


class BossChatTextMessage(BossRawModel):
    received: bool = Field(description="true 为 HR 发来，false 为本人发出")
    time: int = Field(description="毫秒级时间戳")
    body: BossChatTextBody = Field(description="文本消息内容")


class BossChatHistoryData(BossRawModel):
    messages: list[dict[str, object]] = Field(
        description="会话消息原始列表，混杂文本消息与职位卡片"
    )


class BossChatHistoryResponse(BossRawModel):
    zp_data: BossChatHistoryData = Field(description="聊天历史数据")


class BossChatMessage(BaseModel):
    # AI: 平台侧消息只报事实，方向与时间不做领域解释，会话语义由 service 承担
    sender: Literal["me", "hr"] = Field(description="me 为本人发出，hr 为对方发来")
    content: str = Field(description="消息正文")
    sent_at: datetime = Field(description="消息时间")


class BossChatObservation(BaseModel):
    # AI: 一次打招呼尝试的平台侧结果，不含 status/initiator，由 service 组装成会话
    job_id: str = Field(description="本次尝试的目标岗位，用于与投递目标对齐")
    sent: bool = Field(default=False, description="本次是否点了发送并等到回显")
    messages: list[BossChatMessage] = Field(
        default_factory=list, description="当前会话消息，按时间升序"
    )
    error: str | None = Field(default=None, description="尝试失败原因，成功时为 null")
