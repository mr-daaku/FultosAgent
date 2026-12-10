"""Use the current task worker's browser history from browser tools."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fultos.drivers.browser.edge_cdp import EdgeCDP
from fultos.drivers.windows import edge
from fultos.drivers.windows.edge_tabs import BrowserTabs
from fultos.tools.base import ToolContext, input_mode, pause_for_owner

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext


def session(ctx: ToolContext) -> BrowserTabs | None:
    tabs = ctx.extra.get("browser_tabs")
    return tabs if isinstance(tabs, BrowserTabs) else None


async def open_page(ctx: ToolContext, url: str, *, youtube: bool = False,
                    new_tab: bool = False) -> str:
    ctx.extra.pop("verified_edge_url", None)
    if isolated := await cdp(ctx):
        driver, context = isolated
        page = await driver.navigate(context, url, youtube=youtube, new_tab=new_tab)
        ctx.extra["verified_edge_url"] = page.url
        return page.url
    if new_tab:
        return await asyncio.to_thread(edge.open_new, url)
    if tabs := session(ctx):
        return await asyncio.to_thread(tabs.open, url, input_mode(ctx), pause_for_owner(ctx),
                                       reuse_youtube=youtube)
    return await asyncio.to_thread(edge.open_url, url)


async def cdp(ctx: ToolContext) -> tuple[EdgeCDP, BrowserContext] | None:
    config = getattr(getattr(ctx.settings, "agent", None), "fast_path", None)
    driver = ctx.extra.get("edge_cdp")
    if config and config.enabled and config.edge_cdp and isinstance(driver, EdgeCDP):
        if browser := await driver.start():
            return driver, browser
    return None
