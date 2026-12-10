"""Select a YouTube result in Edge and verify that its playback advances."""

from __future__ import annotations

import asyncio
from functools import partial
from time import monotonic, perf_counter

from pydantic import BaseModel, Field

from fultos.core.logger import get_logger
from fultos.drivers.browser import media
from fultos.drivers.windows import edge, edge_tabs, start_menu, youtube
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
)
from fultos.tools.browser._navigation import cdp, open_page, session
from fultos.tools.browser._player import _pointer, _verify_playing

log = get_logger("browser")
POLL_SECONDS = 0.35
_GENERIC = frozenset({"song", "music", "video", "gaana", "gana"})


class PlayYoutubeParams(BaseModel):
    query: str = Field(min_length=1, max_length=1000, description="Video search or YouTube link")


class PlayYoutube(Tool[PlayYoutubeParams]):
    name = "browser.play_youtube"
    description = (
        "Play the first video result for a music/video query or play a YouTube watch link "
        "in Microsoft Edge. Returns success when the requested video's playhead advances."
    )
    risk = Risk.MEDIUM
    Params = PlayYoutubeParams
    timeout_s = 35

    async def run(self, args: PlayYoutubeParams, ctx: ToolContext) -> ToolResult:
        started = perf_counter()
        try:
            query = args.query.strip()
            if not query:
                raise ValueError("Enter a video search or YouTube link.")
            video_id = youtube.video_id(query)
            url = (f"https://www.youtube.com/watch?v={video_id}" if video_id
                   else edge.search_url(query, youtube=True))
            if isolated := await cdp(ctx):
                driver, context = isolated
                page = await driver.navigate(context, url, youtube=True)
                return ToolResult(ok=True, data=await media.play(page, search=not video_id))
            tabs = session(ctx)
            reused = await asyncio.to_thread(_reusable, tabs, query) if tabs else None
            if reused:
                hwnd, target = reused
                try:
                    first, last = await _verify_playing(hwnd, target, ctx, timeout_s=3)
                except RuntimeError:
                    log.info("Existing YouTube playhead stalled. Checking a fresh result.")
                    reused = None
            if reused is None:
                await open_page(ctx, url, youtube=True)
                hwnd, target = await (_watch_window(video_id) if video_id else _select(query, ctx))
                first, last = await _verify_playing(hwnd, target, ctx)
            if tabs:
                await asyncio.to_thread(tabs.remember, hwnd, "playing", query=query.casefold())
            log.info(f"YouTube playhead advanced {first:.1f} → {last:.1f} s "
                     f"in {(perf_counter() - started):.2f} s reused={bool(reused)}")
            return ToolResult(ok=True, data={
                "browser": "Microsoft Edge", "video_id": target,
                "position_from_s": first, "position_to_s": last,
                "reused": bool(reused),
            })
        except Exception as exc:  # noqa: BLE001 — tool errors stay in the task
            log.warning(f"YouTube playback failed: {type(exc).__name__}")
            return ToolResult(ok=False, error=str(exc))


def _reusable(tabs: edge_tabs.BrowserTabs, query: str) -> tuple[int, str] | None:
    query = query.casefold()
    if query not in _GENERIC or not (tab := tabs.choose(youtube=True)) or not tab.selected:
        return None
    visit = tabs.visited.get(tab.ident)
    if not visit or visit.outcome != "playing" or visit.query != query:
        return None
    try:
        edge_tabs.focus(tab)
    except (OSError, RuntimeError):
        return None
    active = edge_tabs.address(tab.hwnd)
    target = youtube.video_id(active)
    if not target or not edge_tabs.same_url(active, visit.url):
        return None
    if (player := youtube.player(tab.hwnd, target)) and player.playing and not player.ad:
        return tab.hwnd, target
    return None


def _youtube_windows() -> list[int]:
    return [hwnd for hwnd, title in start_menu.open_windows("Microsoft Edge")
            if "youtube" in title.casefold()]


async def _watch_window(video_id: str) -> tuple[int, str]:
    deadline = monotonic() + 8
    while monotonic() < deadline:
        for hwnd in await asyncio.to_thread(_youtube_windows):
            if await asyncio.to_thread(youtube.player, hwnd, video_id) is not None:
                return hwnd, video_id
        await asyncio.sleep(POLL_SECONDS)
    raise RuntimeError("The requested YouTube player did not load in Edge.")


async def _select(query: str, ctx: ToolContext) -> tuple[int, str]:
    deadline = monotonic() + 8
    scrolled = False
    while monotonic() < deadline:
        for hwnd in await asyncio.to_thread(_youtube_windows):
            page = await asyncio.to_thread(youtube.search_page, hwnd, query)
            if page is None:
                continue
            if page.result:
                video_id, point = page.result
                invoke = partial(youtube.click_result, hwnd, query, video_id)
                await _pointer(ctx, hwnd, point, "Play YouTube result", invoke=invoke)
                log.info("Selected a YouTube result from the Edge accessibility tree")
                return hwnd, video_id
            if not scrolled and monotonic() >= deadline - 5:
                await _pointer(ctx, hwnd, page.scroll_point, "Scroll YouTube results", amount=4)
                scrolled = True
            break
        await asyncio.sleep(POLL_SECONDS)
    raise RuntimeError("No playable YouTube result was visible in Edge.")




TOOL = PlayYoutube()
