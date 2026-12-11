import asyncio
from collections.abc import AsyncIterator
from typing import Literal

from pydantic import Field
from rebrowser_playwright.async_api import Page

from job_hunt.platforms import CollectOptions
from job_hunt.schemas import JobPosting, TimeInterval

from .raw_schemas import Job51CardData


# AI: 值域与 code 一一对应、内联在字段元数据里，与 BOSS 的 CollectBossOptions 同构
class CollectJob51Options(CollectOptions):
    city: Literal[
        "北京",
        "上海",
        "广州",
        "深圳",
        "武汉",
        "西安",
        "杭州",
        "南京",
        "成都",
        "重庆",
        "东莞",
        "佛山",
        "珠海",
        "中山",
        "惠州",
        "汕头",
        "江门",
        "湛江",
        "肇庆",
        "清远",
        "潮州",
        "河源",
        "揭阳",
        "茂名",
        "汕尾",
        "梅州",
        "广东省",
    ] = Field(
        default="广州",
        description="采集城市中文名，映射到 51job 的城市拼音路径",
        json_schema_extra={
            "codes": {
                "北京": "beijing",
                "上海": "shanghai",
                "广州": "guangzhou",
                "深圳": "shenzhen",
                "武汉": "wuhan",
                "西安": "xian",
                "杭州": "hangzhou",
                "南京": "nanjing",
                "成都": "chengdu",
                "重庆": "chongqing",
                "东莞": "dongguan",
                "佛山": "foshan",
                "珠海": "zhuhai",
                "中山": "zhongshan",
                "惠州": "huizhou",
                "汕头": "shantou",
                "江门": "jiangmen",
                "湛江": "zhanjiang",
                "肇庆": "zhaoqing",
                "清远": "qingyuan",
                "潮州": "chaozhou",
                "河源": "heyuan",
                "揭阳": "jieyang",
                "茂名": "maoming",
                "汕尾": "shanwei",
                "梅州": "meizhou",
                "广东省": "guangdongsheng",
            }
        },
    )
    publish_time: Literal["", "24小时内", "近三天", "近一周", "近一月"] = Field(
        default="",
        description="发布时间，空字符串表示不限",
        json_schema_extra={
            "codes": {
                "24小时内": "rt0",
                "近三天": "rt1",
                "近一周": "rt2",
                "近一月": "rt3",
            }
        },
    )
    industry: Literal[
        "",
        "计算机软件",
        "互联网/电子商务",
        "电子技术/半导体/集成电路",
        "金融/投资/证券",
        "房地产",
        "教育/培训/院校",
    ] = Field(
        default="",
        description="行业分类，空字符串表示不限；值域是常用子集",
        json_schema_extra={
            "codes": {
                "计算机软件": "hy01",
                "互联网/电子商务": "hy32",
                "电子技术/半导体/集成电路": "hy02",
                "金融/投资/证券": "hy03",
                "房地产": "hy26",
                "教育/培训/院校": "hy23",
            }
        },
    )
    education: Literal[
        "", "初中及以下", "高中/中技/中专", "大专", "本科", "硕士", "博士", "无学历要求"
    ] = Field(
        default="",
        description="学历要求，空字符串表示不限",
        json_schema_extra={
            "codes": {
                "初中及以下": "ed01",
                "高中/中技/中专": "ed02",
                "大专": "ed03",
                "本科": "ed04",
                "硕士": "ed05",
                "博士": "ed06",
                "无学历要求": "ed07",
            }
        },
    )
    company_size: Literal[
        "",
        "少于50人",
        "50-150人",
        "150-500人",
        "500-1000人",
        "1000-5000人",
        "5000-10000人",
        "10000人以上",
    ] = Field(
        default="",
        description="公司规模，51job 单选；空字符串表示不限",
        json_schema_extra={
            "codes": {
                "少于50人": "cs01",
                "50-150人": "cs02",
                "150-500人": "cs03",
                "500-1000人": "cs04",
                "1000-5000人": "cs05",
                "5000-10000人": "cs06",
                "10000人以上": "cs07",
            }
        },
    )
    experience: list[
        Literal["在校生", "1-3年", "3-5年", "5-10年", "10年以上", "无需经验"]
    ] = Field(
        default_factory=list,
        description="工作经验，51job 可多选拼下划线；空列表表示不限",
        json_schema_extra={
            "codes": {
                "在校生": "we01",
                "1-3年": "we02",
                "3-5年": "we03",
                "5-10年": "we04",
                "10年以上": "we05",
                "无需经验": "we06",
            }
        },
    )
    next_page_interval: TimeInterval = Field(
        default_factory=lambda: TimeInterval(min_seconds=5.0, max_seconds=10.0),
        description="翻页前的随机等待区间（秒）；51job 无账号级风控但照旧限速",
    )

    def _code(self, field_name: str, value: str) -> str:
        extra: object = type(self).model_fields[field_name].json_schema_extra
        if not isinstance(extra, dict):
            raise TypeError(f"{field_name} 缺少 code 映射")
        codes: object = extra.get("codes")
        if not isinstance(codes, dict) or value not in codes:
            raise ValueError(f"{field_name} 的值 {value!r} 无对应 code")
        return str(codes[value])

    @property
    def url(self) -> str:
        # AI: 51job 老版是路径式筛选，各码按下划线拼接；顺序与站点原生一致
        parts: list[str] = []
        if self.publish_time:
            parts.append(self._code("publish_time", self.publish_time))
        if self.industry:
            parts.append(self._code("industry", self.industry))
        if self.education:
            parts.append(self._code("education", self.education))
        if self.company_size:
            parts.append(self._code("company_size", self.company_size))
        parts.extend(self._code("experience", value) for value in self.experience)
        segment = "_".join(parts)
        base = f"https://jobs.51job.com/{self._code('city', self.city)}"
        return f"{base}/{segment}/" if segment else f"{base}/"

    def page_url(self, page: int) -> str:
        return f"{self.url}p{page}/"


class CollectWorker:
    def __init__(
        self,
        page: Page,
        options: CollectJob51Options | None = None,
    ) -> None:
        self.page = page
        self.options: CollectJob51Options = options or CollectJob51Options()

    async def run(self) -> AsyncIterator[JobPosting]:
        for page_num in range(self.options.page_start, self.options.page_end + 1):
            url = self.options.page_url(page_num)
            await self.page.goto(url, wait_until="domcontentloaded")
            async for job in self._extract_job():
                yield job
            if await self.page.get_by_role(
                "link", name="下一页", exact=True
            ).is_disabled():
                break
            if page_num < self.options.page_end:
                await asyncio.sleep(self.options.next_page_interval.sample())

    async def _extract_job(self) -> AsyncIterator[JobPosting]:
        cards_locator = await self.page.locator("div.e[sensorsdata]").all()
        for card_locator in cards_locator:
            await card_locator.wait_for(state="visible")
            raw = await card_locator.get_attribute("sensorsdata") or ""
            data = Job51CardData.parse(raw)
            tag_fields = self._parse_tag_fields(
                await card_locator.locator("p.order").inner_text()
            )

            yield data.to_job_posting(
                job_url=await card_locator.locator("p.info span.title a").get_attribute(
                    "href"
                ),
                company_url=await card_locator.locator("p.info a.name").get_attribute(
                    "href"
                ),
                company_name=await card_locator.locator("p.info a.name").inner_text(),
                company_nature=tag_fields.get("公司性质", ""),
                company_size=tag_fields.get("公司规模", ""),
                description=await card_locator.locator("p.text").get_attribute("title"),
                collected_from=self.page.url,
            )

    def _parse_tag_fields(self, order_text: str) -> dict[str, str]:
        # AI: p.order 是「学历要求：X|工作经验：Y」形式，拆成字典供缺字段时兜底
        result: dict[str, str] = {}
        for part in order_text.split("|"):
            kv = part.split("：")
            if len(kv) == 2:
                result[kv[0].strip()] = kv[1].strip()
        return result
