"""Pause or play a recommendation in an existing YouTube tab in Edge."""

from __future__ import annotations

import asyncio
from functools import partial
from typing import Literal

from pydantic import BaseModel

from fultos.core.logger import get_logger
from fultos.drivers.browser import media
from fultos.drivers.windows import edge, edge_tabs, youtube, youtube_sidebar
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.tools.browser._navigation import cdp, session
from fultos.tools.browser._player import _pointer, _verify_playing

log = get_logger("browser")


class YouTubeControlParams(BaseModel):
    action: Literal["pause", "next"]


class YouTubeControl(Tool[YouTubeControlParams]):
    name = "browser.youtube_control"
    description = ("Pause the current YouTube video or play another video from its "
                   "recommendations in the same open Microsoft Edge tab. Verify the effect.")
    risk = Risk.MEDIUM
    Params = YouTubeControlParams
    timeout_s = 27

    async def run(self, args: YouTubeControlParams, ctx: ToolContext) -> ToolResult:
        tabs = session(ctx) or edge_tabs.BrowserTabs()
        try:
            if isolated := await cdp(ctx):
                driver, context = isolated
                if page := driver.active(context, youtube=True):
                    return ToolResult(ok=True, data=await media.control(page, args.action))
            tab = await asyncio.to_thread(tabs.choose, youtube=True)
            if tab is None:
                raise RuntimeError("No YouTube tab is open in Edge.")
            await asyncio.to_thread(edge_tabs.focus, tab)
            current = await _video_in_tab(tab.hwnd)
            if current is None:
                raise RuntimeError("There is no video open in the selected YouTube tab.")
            if args.action == "pause":
                data = await _pause(ctx, tab.hwnd, current)
            else:
                data = await _next(ctx, tab.hwnd, current)
            await asyncio.to_thread(tabs.remember, tab.hwnd,
                                    "paused" if args.action == "pause" else "playing")
            log.info(f"YouTube {args.action} verified in the existing Edge tab")
            return ToolResult(ok=True, data=data)
        except Exception as exc:  # noqa: BLE001 — native failures are observations
            log.warning(f"YouTube {args.action} failed: {type(exc).__name__}")
            return ToolResult(ok=False, error=str(exc))


async def _video_in_tab(hwnd: int) -> str | None:
    for _ in range(5):
        if current := youtube.video_id(await asyncio.to_thread(edge_tabs.address, hwnd)):
            return current
        await asyncio.sleep(0.15)
    return None


async def _pause(ctx: ToolContext, hwnd: int, current: str) -> dict:
    player = await asyncio.to_thread(youtube.player, hwnd, current)
    if player and player.paused:
        return {"action": "pause", "video_id": current, "paused": True}
    if player is None or not player.playing or not player.play_button:
        raise RuntimeError("Cannot locate the active YouTube pause control.")
    await _pointer(ctx, hwnd, player.play_button, "Pause YouTube",
                   invoke=partial(youtube.click_player, hwnd, current, "pause"))
    for _ in range(6):
        player = await asyncio.to_thread(youtube.player, hwnd, current)
        if player and player.paused:
            return {"action": "pause", "video_id": current, "paused": True}
        await asyncio.sleep(0.2)
    raise RuntimeError("YouTube did not report paused playback.")


async def _next(ctx: ToolContext, hwnd: int, current: str) -> dict:
    found = None
    for attempt in range(4):
        found = await asyncio.to_thread(youtube_sidebar.recommendation, hwnd, current)
        if found:
            break
        if attempt == 1:
            await asyncio.to_thread(edge.document_scroll, hwnd, pages=1, youtube=True)
        await asyncio.sleep(0.25)
    if found is None:
        raise RuntimeError("No other video is visible in this YouTube recommendation list.")
    target, point = found
    await _pointer(ctx, hwnd, point, "Play recommended YouTube video",
                   invoke=partial(youtube_sidebar.invoke, hwnd, current, target))
    first, last = await _verify_playing(hwnd, target, ctx)
    return {"action": "next", "previous_video_id": current, "video_id": target,
            "position_from_s": first, "position_to_s": last}


TOOL = YouTubeControl()
