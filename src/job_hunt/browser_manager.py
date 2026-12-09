import pathlib
import subprocess
import urllib.parse
import urllib.request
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

# AI: 目前只支持 Windows
LOCAL_CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


class BrowserError(Exception):
    """browser-open / browser-close 的失败，消息直接给用户看。"""


class BrowserManager:
    _p: Playwright
    _browser: Browser
    _context: BrowserContext

    def __init__(
        self,
        cdp_endpoint_url: str = "http://127.0.0.1:9222",
        user_data_dir: pathlib.Path | None = None,
        pw_expect_timeout: float = 15_000,
        slow_mo: float | None = 2_000,
    ) -> None:
        self.cdp_endpoint_url = cdp_endpoint_url
        self.user_data_dir = user_data_dir
        self.slow_mo = slow_mo
        self.pw_expect_timeout = pw_expect_timeout

    def open_browser(self) -> bool:
        """启动 Chrome，返回是否真的起了新进程；端点已有浏览器时返回 False。"""
        # AI: 端点已有浏览器时不启动第二个：同用户目录会交接给已有实例、新进程立刻退出，
        # AI: 不同用户目录抢不到端口；两种都会让后续命令连到不是自己开的浏览器
        if self._endpoint_alive():
            logger.info(f"{self.cdp_endpoint_url} 已有浏览器在运行，跳过启动")
            return False
        # AI: Chrome 136 起用默认用户目录时调试端口不生效，必须给独立目录；
        # AI: Chrome 是独立进程，这里起完就不管，关它走 close_browser 的 CDP
        if self.user_data_dir is None:
            raise BrowserError("没有指定用户目录，用 --user-data-dir 给出一个独立目录")
        if not pathlib.Path(LOCAL_CHROME_PATH).is_file():
            raise BrowserError(f"没有找到 Chrome：{LOCAL_CHROME_PATH}")
        port = urllib.parse.urlsplit(self.cdp_endpoint_url).port or 9222
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(
            [
                LOCAL_CHROME_PATH,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={self.user_data_dir}",
                "--no-first-run",
                "--start-maximized",
                "--disable-features=LocalNetworkAccessChecks",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True

    def _endpoint_alive(self) -> bool:
        # AI: /json/version 是 CDP 的探活接口，连得上就说明端口上已经有浏览器
        url = f"{self.cdp_endpoint_url.rstrip('/')}/json/version"
        try:
            with urllib.request.urlopen(url, timeout=1):
                return True
        except OSError:
            return False

    async def close_browser(self) -> None:
        # AI: browser-open 与 browser-close 是两次独立调用，进程句柄传不过来，
        # AI: 所以关浏览器只能靠 CDP 让 Chrome 自己退出
        async with async_playwright() as playwright:
            try:
                browser = await playwright.chromium.connect_over_cdp(
                    self.cdp_endpoint_url
                )
            except PlaywrightError as exc:
                # AI: Playwright 的异常带多行 Call log，对用户没用，只留第一行原因
                raise BrowserError(
                    f"连不上 {self.cdp_endpoint_url}：{str(exc).splitlines()[0]}"
                ) from exc
            # AI: 对 CDP 连接的 browser.close() 只断开连接、不关浏览器，
            # AI: 要真正退出 Chrome 得给浏览器级会话发 Browser.close
            session = await browser.new_browser_cdp_session()
            await session.send("Browser.close")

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
        if getattr(self, "_browser", None):
            for browser_context in self._browser.contexts:
                await self._prepare_for_close(browser_context=browser_context)
                await browser_context.close()
            await self._browser.close()

        if p := getattr(self, "_p", None):
            await p.stop()
