import asyncio
import pathlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from types import TracebackType
from typing import Self

from loguru import logger
from rebrowser_playwright.async_api import (
    Browser,
    BrowserContext,
    Playwright,
    async_playwright,
)
from rebrowser_playwright.async_api import (
    Error as PlaywrightError,
)
from rebrowser_playwright.async_api import expect as pw_expect


class BrowserManager:
    _p: Playwright
    _browser: Browser

    def __init__(
        self,
        endpoint_url: str = "http://127.0.0.1:9222",
        pw_expect_timeout_ms: float = 15_000,
        slow_mo: float | None = 2_000,
    ) -> None:
        self.endpoint_url = endpoint_url
        self.slow_mo = slow_mo
        self.pw_expect_timeout_ms = pw_expect_timeout_ms

    @asynccontextmanager
    async def new_browser_context(
        self,
        storage_state: pathlib.Path | str | None = None,
    ) -> AsyncGenerator[BrowserContext]:
        if storage_state and pathlib.Path(storage_state).exists():
            browser_context = await self._browser.new_context(
                storage_state=storage_state, no_viewport=True
            )
        else:
            browser_context = await self._browser.new_context(no_viewport=True)
        try:
            yield browser_context
        finally:
            if storage_state:
                await browser_context.storage_state(path=storage_state)
            await self._prepare_for_close(browser_context=browser_context)
            await browser_context.close()

    @staticmethod
    async def _prepare_for_close(browser_context: BrowserContext) -> None:
        logger.debug("在清理前停止后台网络活动")
        for page in browser_context.pages:
            try:
                await page.goto(
                    "about:blank",
                    wait_until="commit",
                )
            except PlaywrightError as e:
                logger.warning(
                    f"页面无法导航至about:blank: {e}",
                )
        try:
            await browser_context.unroute_all(behavior="wait")
        except PlaywrightError as e:
            logger.warning(f"无法清理路由处理器:{e}")

    async def __aenter__(self) -> Self:
        try:
            self._p = await async_playwright().start()
            self._browser = await self._p.chromium.connect_over_cdp(
                endpoint_url=self.endpoint_url, slow_mo=self.slow_mo
            )
            pw_expect.set_options(timeout=self.pw_expect_timeout_ms)
        except Exception:
            try:
                await self.__aexit__()
            except Exception:
                logger.exception("启动失败后的清理出现异常")
            raise
        finally:
            self.stop = self.__aexit__
        return self

    async def start(self) -> Self:
        return await self.__aenter__()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_val: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        if getattr(self, "_browser", None):
            for browser_context in self._browser.contexts:
                await self._prepare_for_close(browser_context=browser_context)
                await browser_context.close()
            await self._browser.close()

        if p := getattr(self, "_p", None):
            await p.stop()


async def test() -> None:

    browser_manager = BrowserManager()
    await browser_manager.start()
    storage_state = pathlib.Path(
        r"D:\human-ai-co-build-project\rpa-like\output\job-data\states\boss.json"
    )
    try:
        async with browser_manager.new_browser_context(
            storage_state=storage_state
        ) as browser_context:
            if browser_context.pages:
                page = browser_context.pages[0]
            else:
                page = await browser_context.new_page()
            from job_hunt_workflow.platforms.boss import BossPage

            boss_page = BossPage(page=page)
            async for data in boss_page.collect("boss.collect"):
                print(data)
            await page.wait_for_timeout(20_000)
    finally:
        await browser_manager.stop()


if __name__ == "__main__":
    asyncio.run(test())
