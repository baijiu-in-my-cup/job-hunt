import asyncio
import random
from collections.abc import AsyncIterator, Awaitable
from urllib.parse import urlparse

from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, model_validator
from rebrowser_playwright.async_api import Page, Response
from rebrowser_playwright.async_api import expect as pw_expect

from job_hunt_workflow.schemas import JobPosting

from .raw_schemas import BossJobListResponse


class CollectOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str = Field(
        default="广州",
        description="采集城市中文名；合法值：北京/上海/广州/深圳/武汉/西安/杭州/南京/成都/重庆/东莞/佛山/珠海/中山/惠州",
        json_schema_extra={
            "codes": {
                "北京": "101010100",
                "上海": "101020100",
                "广州": "101280100",
                "深圳": "101280600",
                "武汉": "101200100",
                "西安": "101110100",
                "杭州": "101210100",
                "南京": "101190100",
                "成都": "101270100",
                "重庆": "101040100",
                "东莞": "101281600",
                "佛山": "101280800",
                "珠海": "101280700",
                "中山": "101281700",
                "惠州": "101280300",
            }
        },
    )
    education: str = Field(
        default="本科",
        description="学历要求中文名，空字符串表示不限；合法值：初中及以下/高中/中专/中技/大专/本科/硕士/博士",
        json_schema_extra={
            "codes": {
                "初中及以下": "209",
                "中专/中技": "208",
                "中技": "208",
                "中专": "208",
                "高中": "206",
                "大专": "202",
                "本科": "203",
                "硕士": "204",
                "博士": "205",
            }
        },
    )
    industry: str = Field(
        default="",
        description="行业中文名，空字符串表示不限；合法值：互联网/电子商务/计算机软件/生活服务(O2O)/企业服务/医疗健康/游戏/社交网络与媒体",
        json_schema_extra={
            "codes": {
                "互联网": "0",
                "电子商务": "1",
                "计算机软件": "2",
                "生活服务(O2O)": "3",
                "企业服务": "4",
                "医疗健康": "5",
                "游戏": "6",
                "社交网络与媒体": "7",
            }
        },
    )
    company_size: list[str] = Field(
        default_factory=lambda: ["20-99人", "100-499人"],
        description="公司规模中文名列表，BOSS 原生多选一次拼成 scale 参数；空列表表示不限；合法值：0-20人/20-99人/100-499人/500-999人/1000-9999人/10000人以上",
        json_schema_extra={
            "codes": {
                "0-20人": "301",
                "20-99人": "302",
                "100-499人": "303",
                "500-999人": "304",
                "1000-9999人": "305",
                "10000人以上": "306",
            }
        },
    )
    experience: list[str] = Field(
        default_factory=lambda: ["1-3年"],
        description="工作经验中文名列表，BOSS 原生多选一次拼成 experience 参数；空列表表示不限；合法值：不限/在校生/应届生/经验不限/1年以内/1-3年/3-5年/5-10年/10年以上",
        json_schema_extra={
            "codes": {
                "不限": "0",
                "在校生": "108",
                "应届生": "102",
                "经验不限": "101",
                "1年以内": "103",
                "1-3年": "104",
                "3-5年": "105",
                "5-10年": "106",
                "10年以上": "107",
            }
        },
    )
    page_start: int = Field(
        default=1,
        ge=1,
        le=100,
        description="起始页码（含）；BOSS 靠滚动加载，页码是采集上限而非站点分页",
    )
    page_end: int = Field(
        default=1,
        ge=1,
        le=100,
        description="结束页码（含），必须大于等于 page_start",
    )
    response_timeout_seconds: float = Field(
        default=10.0,
        gt=0.0,
        description="等待列表接口响应的秒数，超时视为该页采集失败",
    )
    min_delay_seconds: float = Field(
        default=25.0,
        ge=0.0,
        le=60.0,
        description="导航与滚动前的最小随机等待秒数；BOSS 风控严格，不建议低于 25",
    )
    max_delay_seconds: float = Field(
        default=45.0,
        ge=0.0,
        le=60.0,
        description="导航与滚动前的最大随机等待秒数，必须大于等于 min_delay_seconds",
    )
    min_card_delay_seconds: float = Field(
        default=2.0,
        ge=0.0,
        le=30.0,
        description="每次点击岗位卡片前的最小随机等待秒数，避免机械连续点击",
    )
    max_card_delay_seconds: float = Field(
        default=5.0,
        ge=0.0,
        le=30.0,
        description="每次点击岗位卡片前的最大随机等待秒数，必须大于等于 min_card_delay_seconds",
    )

    def _code_of(self, field_name: str, value: str) -> str:
        # AI: 映射内联在字段元数据中而非模块级常量表，校验与 URL 生成共用同一份数据
        extra: object = type(self).model_fields[field_name].json_schema_extra
        if not isinstance(extra, dict):
            raise TypeError(f"{field_name} 缺少 code 映射")
        codes: object = extra.get("codes")
        if not isinstance(codes, dict):
            raise TypeError(f"{field_name} 缺少 codes 映射")
        if value not in codes:
            valid = "/".join(str(key) for key in codes)
            raise ValueError(f"{field_name} 的值 {value!r} 非法，合法值：{valid}")
        return str(codes[value])

    @model_validator(mode="after")
    def validate_ranges(self) -> CollectOptions:
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds 不能小于 min_delay_seconds")
        if self.max_card_delay_seconds < self.min_card_delay_seconds:
            raise ValueError("max_card_delay_seconds 不能小于 min_card_delay_seconds")
        if self.page_end < self.page_start:
            raise ValueError("page_end 不能小于 page_start")
        self._code_of("city", self.city)
        if self.education:
            self._code_of("education", self.education)
        if self.industry:
            self._code_of("industry", self.industry)
        if self.experience:
            self._code_of("experience", self.experience[0])
        for size in self.company_size:
            self._code_of("company_size", size)
        return self

    @property
    def url(self) -> str:
        # AI: 手写拼接而非 urlencode，保持与 v0 一致：逗号不转义，避免 BOSS 风控差异
        params = {
            "query": "",
            "city": self._code_of("city", self.city),
        }
        if self.experience:
            # AI: BOSS 经验原生多选，实测 experience=104,105 时页面显示"工作经验(2)"
            params["experience"] = ",".join(
                self._code_of("experience", value) for value in self.experience
            )
        if self.education:
            params["degree"] = self._code_of("education", self.education)
        if self.industry:
            params["industry"] = self._code_of("industry", self.industry)
        if self.company_size:
            params["scale"] = ",".join(
                self._code_of("company_size", size) for size in self.company_size
            )
        query = "&".join(f"{key}={value}" for key, value in params.items())
        return f"https://www.zhipin.com/web/geek/jobs?{query}"


# AI: 响应异常与业务错误共用一种异常，仅携带 response；登录失效还是风控由外层判断
class ResponseError(Exception):
    def __init__(self, message: str, *, response: Response) -> None:
        super().__init__(message)
        self.response = response


class CollectWorker:
    def __init__(
        self,
        page: Page,
        options: CollectOptions | None = None,
    ) -> None:
        self.page = page
        self.options: CollectOptions = options or CollectOptions()
        self.target_endpoint_set = {
            "/wapi/zpgeek/search/joblist.json",
            "/wapi/zpgeek/pc/recommend/job/list.json",
        }
        self._responses: asyncio.Queue[BossJobListResponse | ResponseError] = (
            asyncio.Queue()
        )
        self._response_tasks: set[asyncio.Task[None]] = set()

    def is_target_response(self, response: Response) -> bool:
        url_path = urlparse(response.url).path
        for target_endpoint in self.target_endpoint_set:
            if target_endpoint in url_path:
                return True
        return False

    def _on_response(self, response: Response) -> None:
        # AI: 点详情卡片的自动滚动会提前触发下一页加载；常驻监听避免这类响应丢失
        if not self.is_target_response(response):
            return
        task = asyncio.create_task(self._snapshot(response))
        self._response_tasks.add(task)
        # AI: 持有任务引用防止未完成就被 GC 回收；完成后移除，集合只保留仍在跑的。
        # AI: 用 discard 而非 remove——回调可能重复触发，缺元素时不应报错
        task.add_done_callback(self._response_tasks.discard)

    async def _snapshot(self, response: Response) -> None:
        # AI: 后台任务里抛出的异常没人接收，统一转成 ResponseError 塞进队列，由 _take_response
        # AI: 在 run() 的调用栈上抛出。只兜 Exception：CancelledError 属于 BaseException，
        # AI: 在这里被吞掉会让 Ctrl+C 和上层取消失效
        try:
            payload = await response.json()
            if response.status != 200 or not isinstance(payload, dict):
                raise ResponseError("响应异常", response=response)
            if payload.get("code") != 0:
                raise ResponseError(
                    f"业务错误：code={payload.get('code')}", response=response
                )
            job_list = BossJobListResponse.model_validate(payload)
        except ResponseError as exc:
            await self._responses.put(exc)
        except Exception as exc:  # noqa: BLE001
            await self._responses.put(
                ResponseError(
                    f"响应处理失败：{type(exc).__name__}: {exc}", response=response
                )
            )
        else:
            await self._responses.put(job_list)

    async def run(
        self,
    ) -> AsyncIterator[JobPosting]:
        self.page.on("response", self._on_response)
        try:
            for page_index in range(1, self.options.page_end + 1):
                response = await self._take_page(page_index)
                if page_index < self.options.page_start:
                    # AI: 目标页之前的响应只用来推进滚动位置，不点详情不入库
                    continue
                for item in response.zp_data.job_list:
                    job = item.to_job_posting(collected_from=self.options.url)
                    await self._fill_detail(job)
                    yield job
        finally:
            self.page.remove_listener("response", self._on_response)
            if self._response_tasks:
                # AI: 清理阶段不能抛异常，否则会顶掉真正的失败原因；但也不能静默丢弃，
                # AI: 留一行 warning 作为最后一道可观测痕迹
                results = await asyncio.gather(
                    *self._response_tasks, return_exceptions=True
                )
                for result in results:
                    if isinstance(result, BaseException):
                        logger.warning(f"响应快照任务未处理异常：{result!r}")

    async def _take_page(self, page_index: int) -> BossJobListResponse:
        # AI: 提前触发的响应先落队，队列非空就不再滚动，避免重复翻页
        if self._response_tasks:
            # AI: 正常流程要抛出——快照任务失败说明这一页拿不到，继续翻页没有意义。
            # AI: 不加 return_exceptions，与 finally 里的清理路径刻意不同
            await asyncio.gather(*self._response_tasks)
        if self._responses.empty():
            trigger: Awaitable[object] = (
                self.page.goto(self.options.url, wait_until="domcontentloaded")
                if page_index == 1
                else self.page.locator(
                    ".job-card-wrap"
                ).last.scroll_into_view_if_needed()
            )
            await trigger
        return await self._take_response()

    async def _take_response(self) -> BossJobListResponse:
        try:
            payload = await asyncio.wait_for(
                self._responses.get(),
                timeout=self.options.response_timeout_seconds,
            )
        except TimeoutError as exc:
            raise TimeoutError("BOSS 列表响应超时") from exc
        if isinstance(payload, BaseException):
            raise payload
        return payload

    async def _fill_detail(self, job: JobPosting) -> None:
        await asyncio.sleep(
            random.uniform(
                self.options.min_card_delay_seconds,
                self.options.max_card_delay_seconds,
            )
        )
        await self.page.locator(
            f'.job-card-wrap:has(a.job-name[href*="{job.job_id}"]) a.job-name'
        ).click()
        detail_box_locator = self.page.locator(".job-detail-box")

        await pw_expect(
            detail_box_locator.locator(f'a[href*="/job_detail/{job.job_id}.html"]')
        ).to_be_visible()

        job.description = await detail_box_locator.locator("p.desc").inner_text()
        job.detail_address = await detail_box_locator.locator(
            ".job-address-desc"
        ).inner_text()
        # AI: .boss-active-time 只在"今日活跃"等非在线状态出现，在线时节点不存在；
        # AI: .job-boss-info 稳定存在，其文本第二行固定为活跃状态（在线/今日活跃等）
        boss_lines = [
            line.strip()
            for line in (
                await detail_box_locator.locator(".job-boss-info").inner_text()
            ).splitlines()
            if line.strip()
        ]
        job.hr_active_status = boss_lines[1] if len(boss_lines) >= 2 else ""
        if not job.description.strip():
            raise ValueError(f"BOSS 详情缺少职位描述：{job.job_id}")
