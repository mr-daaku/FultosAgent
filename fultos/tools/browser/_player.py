"""Visible pointer actions and playback evidence shared by browser tools."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import partial
from time import monotonic

from fultos.drivers.input import selector, user_activity
from fultos.drivers.windows import win_api, youtube
from fultos.tools.base import (
    ToolContext,
    click_feedback,
    input_mode,
    pause_for_owner,
    point_before_click,
)

POLL_SECONDS = 0.35


async def _verify_playing(
    hwnd: int, video_id: str, ctx: ToolContext, *, timeout_s: float = 22,
) -> tuple[float, float]:
    deadline = monotonic() + timeout_s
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

