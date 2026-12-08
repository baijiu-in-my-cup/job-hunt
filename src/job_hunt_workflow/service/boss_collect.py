import pathlib
from datetime import datetime

from rebrowser_playwright.async_api import Page

from job_hunt_workflow.browser_manager import BrowserManager
from job_hunt_workflow.database.repositories import Repositories
from job_hunt_workflow.platforms.boss import BossPage
from job_hunt_workflow.platforms.boss.collect import CollectOptions
from job_hunt_workflow.schemas import Trace


class BossCollectService:
    def __init__(self, repositories: Repositories) -> None:
        self.repositories = repositories

    async def run(
        self,
        browser_storage_state: pathlib.Path,
        options: CollectOptions,
    ) -> Trace:
        # AI: 运行记录覆盖整个 run，浏览器启动失败也要留下记录；平台层只回吐岗位，
        # domain 与平台绑定，所以由 service 写死
        trace = Trace(
            domain="boss.collect",
            started_at=datetime.now(),
            data={"options": options.model_dump()},
        )
        self.repositories.traces.save(trace)

        # AI: 浏览器生命周期属于 service，CLI 只负责展示 Trace
        try:
            async with (
                BrowserManager() as manager,
                manager.new_browser_context(
                    storage_state=browser_storage_state
                ) as browser_context,
            ):
                page = (
                    browser_context.pages[0]
                    if browser_context.pages
                    else await browser_context.new_page()
                )
                await self._run(page, options, trace.data)
        except BaseException as exc:
            # AI: 中断和普通异常都要把已落库的 started 记录补完整，否则库里只剩一条
            # AI: ended_at 为空的半成品，与"进程仍在运行"无法区分。补完原样抛出
            trace.end(exc)
            self.repositories.traces.save(trace)
            raise

        trace.end()
        self.repositories.traces.save(trace)
        return trace

    async def _run(
        self, page: Page, options: CollectOptions, data: dict[str, object]
    ) -> None:
        # AI: 只接收 trace.data 而不是 Trace——业务循环只需要一个写计数的地方，
        # 不需要知道运行记录的其它字段
        counts = {"collected_count": 0, "new_count": 0, "updated_count": 0}
        try:
            async for job in BossPage(page).collect(options):
                result = self.repositories.jobs.upsert(job)
                counts["collected_count"] += 1
                counts["new_count" if result == "new" else "updated_count"] += 1
        finally:
            # AI: 计数在成功与失败时都要留下，异常继续向上抛给 run 收尾
            data.update(counts)
