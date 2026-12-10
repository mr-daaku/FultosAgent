"""Own a warm Edge DevTools session on loopback with a separate user profile."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from time import time_ns
from typing import TYPE_CHECKING

from fultos.core import latency
from fultos.core.logger import get_logger
from fultos.drivers.windows import edge
from fultos.utils import paths

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Page, Playwright

log = get_logger("browser")
_DEVTOOLS_PATH = re.compile(r"^/devtools/browser/[0-9a-fA-F-]{32,48}$")


def endpoint(marker: Path, started: int) -> str | None:
    try:
        if marker.stat().st_mtime_ns < started:
            return None
        fields = marker.read_text(encoding="ascii").splitlines()
        port = int(fields[0])
        if 1024 <= port <= 65535 and _DEVTOOLS_PATH.fullmatch(fields[1]):
            return f"ws://127.0.0.1:{port}{fields[1]}"
    except (OSError, IndexError, UnicodeError, ValueError):
        pass
    return None


class EdgeCDP:
    def __init__(self, profile: Path | None = None) -> None:
        self.profile = profile or paths.DATA_DIR / "browser_profile"
        self._process: asyncio.subprocess.Process | None = None
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()
        self.last: Page | None = None
        self._unavailable = False

    async def start(self) -> BrowserContext | None:
        async with self._lock:
            if self._browser and self._browser.is_connected() and self._browser.contexts:
                return self._browser.contexts[0]
            if self._unavailable:
                return None
            try:
                async with asyncio.timeout(6):
                    return await self._connect()
            except Exception as exc:  # noqa: BLE001 — installed Edge and Playwright are optional
                log.warning(f"Isolated Edge unavailable: {type(exc).__name__}")
                self._unavailable = True
                await self._stop()
                return None

    async def _connect(self) -> BrowserContext:
        from playwright.async_api import async_playwright

        executable = await asyncio.to_thread(edge._executable)
        if not executable:
            raise OSError("Installed Microsoft Edge is unavailable.")
        await self._stop()
        self.profile.mkdir(parents=True, exist_ok=True)
        marker = self.profile / "DevToolsActivePort"
        started = time_ns()
        with latency.measure("app_load", "Isolated Edge"):
            self._process = await asyncio.create_subprocess_exec(
                executable, f"--user-data-dir={self.profile.resolve()}",
                "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
                "--no-first-run", "--no-default-browser-check", "about:blank",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            address = None
            while not address:
                if self._process.returncode is not None:
                    raise OSError("The dedicated Edge profile is already in use.")
                address = await asyncio.to_thread(endpoint, marker, started)
                if not address:
                    await asyncio.sleep(.05)
            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.connect_over_cdp(address, timeout=4000)
        log.info("Isolated Edge CDP connected on loopback")
        return self._browser.contexts[0]

    async def navigate(self, context: BrowserContext, url: str, *, youtube: bool = False,
                       new_tab: bool = False) -> Page:
        target = edge.normalize_url(url)
        page = None if new_tab else next(
            (item for item in context.pages if edge.same_url(item.url, target)), None,
        )
        if page is None and not new_tab:
            page = self.active(context, youtube=youtube, website=target)
        if page is None:
            page = await context.new_page()
        await page.bring_to_front()
        if not edge.same_url(page.url, target):
            with latency.measure("app_load", "Edge DOM ready"):
                await page.goto(target, wait_until="domcontentloaded", timeout=8000)
            if not edge.same_url(page.url, target):
                raise RuntimeError("Edge did not reach the requested address.")
        self.last = page
        return page

    def active(self, context: BrowserContext, *, youtube: bool = False,
               website: str = "") -> Page | None:
        from urllib.parse import urlsplit

        pages = list(reversed(context.pages))
        if self.last in pages:
            pages.remove(self.last)
            pages.insert(0, self.last)
        if youtube:
            return next((page for page in pages if edge.is_youtube(page.url)), None)
        if website:
            host = urlsplit(website).hostname
            return next((page for page in pages if page.url == "about:blank"
                         or urlsplit(page.url).hostname == host), None)
        return next((page for page in pages if page.url.startswith(("http://", "https://"))), None)

    async def close(self) -> None:
        async with self._lock:
            await self._stop()

    async def _stop(self) -> None:
        from contextlib import suppress

        browser, process, driver = self._browser, self._process, self._pw
        self._browser = self._process = self._pw = self.last = None
        if browser:
            with suppress(Exception):
                await browser.close()
        if process and process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
            with suppress(TimeoutError):
                await asyncio.wait_for(process.wait(), 2)
        if driver:
            with suppress(Exception):
                await driver.stop()
