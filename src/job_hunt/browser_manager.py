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
    _context: BrowserContext

    def __init__(
        self,
        cdp_endpoint_url: str = "http://127.0.0.1:9222",
        pw_expect_timeout: float = 15_000,
        slow_mo: float | None = 2_000,
    ) -> None:
        self.cdp_endpoint_url = cdp_endpoint_url
        self.slow_mo = slow_mo
        self.pw_expect_timeout = pw_expect_timeout

    async def save_storage_state(self, path: pathlib.Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        await self._context.storage_state(path=path)

    @asynccontextmanager
    async def new_browser_context(
        self,
        storage_state: pathlib.Path | str | None = None,
    ) -> AsyncGenerator[BrowserContext]:
        if storage_state:
            # AI: Playwright 写 storage_state 不创建父目录，首次运行会 FileNotFoundError
            pathlib.Path(storage_state).parent.mkdir(parents=True, exist_ok=True)
        if storage_state and pathlib.Path(storage_state).is_file():
            browser_context = await self._browser.new_context(
                storage_state=storage_state, no_viewport=True
            )
        else:
            browser_context = await self._browser.new_context(no_viewport=True)
        try:
            yield browser_context
            if storage_state:
                # AI: 放在 try 末尾而不是 finally：异常时不保存，保存失败也就不会顶掉原始异常
                await browser_context.storage_state(path=storage_state)
        finally:
            await self._prepare_for_close(browser_context=browser_context)
            await browser_context.close()

    @staticmethod
    async def _prepare_for_close(browser_context: BrowserContext) -> None:
        # AI: 移植自 nova-act 的 PlaywrightInstanceManager._prepare_for_close；
        # AI: 原实现服务于其 SSL 校验钩子注册的 route("**")——关闭时在途请求会撞上被拆除的处理器；
        # AI: 本项目未注册任何 route，因此此处不承担防路由竞态的作用，保留意图只是关前静默：
        # AI: 先把页面导到 about:blank 停掉后台网络活动，再关 context。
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
                endpoint_url=self.cdp_endpoint_url, slow_mo=self.slow_mo
            )
            self._context = self._browser.contexts[0]
            pw_expect.set_options(timeout=self.pw_expect_timeout)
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
        # AI: 不遍历 browser.contexts。CDP 连上时 contexts[0] 是用户 Chrome 的默认上下文，
        # AI: 它不是本类开的，按「谁开的谁关」不碰它；自建上下文已在 new_browser_context 的 finally 里关过。
        # AI: browser.close() 在 CDP 下只清理本连接创建的上下文再断开、不关浏览器，充当异常路径的兜底。
        try:
            if browser := getattr(self, "_browser", None):
                await browser.close()
        finally:
            # AI: p.stop() 必须无条件执行，否则 Playwright driver 进程残留
            if p := getattr(self, "_p", None):
                await p.stop()
