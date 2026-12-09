"""Use the current task worker's browser history from browser tools."""

import asyncio

from fultos.drivers.windows import edge
from fultos.drivers.windows.edge_tabs import BrowserTabs
from fultos.tools.base import ToolContext, input_mode, pause_for_owner


def session(ctx: ToolContext) -> BrowserTabs | None:
    tabs = ctx.extra.get("browser_tabs")
    return tabs if isinstance(tabs, BrowserTabs) else None


async def open_page(ctx: ToolContext, url: str, *, youtube: bool = False) -> str:
    if tabs := session(ctx):
        return await asyncio.to_thread(tabs.open, url, input_mode(ctx), pause_for_owner(ctx),
                                       reuse_youtube=youtube)
    return await asyncio.to_thread(edge.open_url, url)
