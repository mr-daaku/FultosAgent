"""Select a YouTube result in Edge and verify that its playback advances."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import partial
from time import monotonic, perf_counter

from pydantic import BaseModel, Field

from fultos.core.logger import get_logger
from fultos.drivers.input import selector, user_activity
from fultos.drivers.windows import edge, start_menu, win_api, youtube
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    click_feedback,
    input_mode,
    pause_for_owner,
    point_before_click,
)

log = get_logger("browser")
POLL_SECONDS = 0.35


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
            await asyncio.to_thread(edge.open_url, url)
            hwnd, target = await (_watch_window(video_id) if video_id else _select(query, ctx))
            first, last = await _verify_playing(hwnd, target, ctx)
            log.info(f"YouTube playhead advanced {first:.1f} → {last:.1f} s "
                     f"in {(perf_counter() - started):.2f} s")
            return ToolResult(ok=True, data={
                "browser": "Microsoft Edge", "video_id": target,
                "position_from_s": first, "position_to_s": last,
            })
        except Exception as exc:  # noqa: BLE001 — tool errors stay in the task
            log.warning(f"YouTube playback failed: {type(exc).__name__}")
            return ToolResult(ok=False, error=str(exc))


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


async def _verify_playing(hwnd: int, video_id: str, ctx: ToolContext) -> tuple[float, float]:
    deadline = monotonic() + 22
    start: float | None = None
    latest_action = monotonic()
    play_clicked = False
    skipped_ads = 0
    while monotonic() < deadline:
        player = await asyncio.to_thread(youtube.player, hwnd, video_id)
        if player and player.playing and not player.ad and player.position is not None:
            if start is not None and player.position > start:
                return start, player.position
            start = player.position
        else:
            start = None
        if player and monotonic() - latest_action >= 1:
            if player.ad and player.skip_button and skipped_ads < 2:
                await _pointer(ctx, hwnd, player.skip_button, "Skip ad",
                               invoke=partial(youtube.click_player, hwnd, video_id, "skip"))
                latest_action = monotonic()
                skipped_ads += 1
            elif not player.ad and player.play_button and not player.playing and not play_clicked:
                await _pointer(ctx, hwnd, player.play_button, "Play video",
                               invoke=partial(youtube.click_player, hwnd, video_id, "play"))
                latest_action = monotonic()
                play_clicked = True
        await asyncio.sleep(POLL_SECONDS)
    raise RuntimeError("Opened YouTube in Edge, but the requested video's timer did not advance.")


async def _pointer(
    ctx: ToolContext, hwnd: int, point: youtube.Point, label: str, *, amount: int = 0,
    invoke: Callable[[], bool] | None = None,
) -> None:
    mode = input_mode(ctx)
    if invoke is not None and mode in {"auto", "uia"}:
        if win_api.foreground_window() != hwnd:
            await asyncio.to_thread(win_api.activate_window, hwnd)
        await point_before_click(ctx, *point, label)
        if await asyncio.to_thread(invoke):
            click_feedback(ctx, *point)
            return
        if mode == "uia":
            raise RuntimeError("Edge refused the accessibility click.")
    mode = "real" if mode == "auto" else mode
    if mode == "real" and pause_for_owner(ctx):
        await asyncio.to_thread(user_activity.wait_until_idle)
    if win_api.foreground_window() != hwnd:
        if not await asyncio.to_thread(win_api.activate_window, hwnd):
            raise RuntimeError("Could not focus the YouTube window in Edge.")
    await point_before_click(ctx, *point, label)
    if win_api.foreground_window() != hwnd or selector.window_at(*point) != hwnd:
        raise RuntimeError("The YouTube target is covered or Edge lost focus.")
    x, y = point
    if amount:
        selector.perform("scroll", mode=mode, x=x, y=y, amount=amount)
    else:
        selector.perform("click", mode=mode, x=x, y=y)
        click_feedback(ctx, x, y)


TOOL = PlayYoutube()
