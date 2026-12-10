"""Scroll an Edge page and verify that the document moved."""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic import BaseModel, Field

from fultos.core.logger import get_logger
from fultos.drivers.browser import media
from fultos.drivers.input import selector, user_activity
from fultos.drivers.windows import edge, edge_scroll, edge_tabs, start_menu, win_api
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    input_mode,
    pause_for_owner,
    point_before_click,
)
from fultos.tools.browser._navigation import cdp, session

log = get_logger("browser")


class ScrollPageParams(BaseModel):
    amount: int = Field(default=1, ge=-3, le=3, description="Pages: +down, -up")
    site: Literal["edge", "youtube"] = "edge"


class ScrollPage(Tool[ScrollPageParams]):
    name = "browser.scroll_page"
    description = (
        "Scroll a page in Microsoft Edge and verify movement. Positive amount moves down."
    )
    risk = Risk.LOW
    Params = ScrollPageParams
    timeout_s = 10

    async def run(self, args: ScrollPageParams, ctx: ToolContext) -> ToolResult:
        try:
            if args.amount == 0:
                raise ValueError("Choose a positive or negative scroll amount.")
            youtube = args.site == "youtube"
            if isolated := await cdp(ctx):
                driver, context = isolated
                if page := driver.active(context, youtube=youtube):
                    return ToolResult(ok=True, data=await media.scroll(page, args.amount))
            mode = input_mode(ctx)
            windows = await asyncio.to_thread(start_menu.open_windows, "Microsoft Edge")
            tabs = session(ctx)
            selected = await asyncio.to_thread(tabs.choose, youtube=youtube) if tabs else None
            if selected:
                await asyncio.to_thread(edge_tabs.focus, selected)
                windows = [(selected.hwnd, selected.title)]
            for hwnd, title in windows:
                if youtube and not selected and "youtube" not in title.casefold():
                    continue
                before = await asyncio.to_thread(edge.document_scroll, hwnd, youtube=youtube)
                if before is not None:
                    result = await _scroll(ctx, hwnd, before, args.amount, youtube, mode)
                else:
                    result = await _scroll_landmarks(ctx, hwnd, args.amount, youtube, mode)
                if result:
                    if tabs and result.ok:
                        await asyncio.to_thread(tabs.remember, hwnd, "scrolled")
                    return result
            raise RuntimeError("No scrollable page was found in the selected Edge window.")
        except Exception as exc:  # noqa: BLE001 — errors are data
            return ToolResult(ok=False, error=str(exc))


async def _scroll(
    ctx: ToolContext, hwnd: int, before: edge.ScrollPosition, amount: int,
    youtube: bool, mode: str,
) -> ToolResult:
    if win_api.foreground_window() != hwnd:
        await asyncio.to_thread(win_api.activate_window, hwnd)
    await point_before_click(ctx, *before.point, "Scroll down" if amount > 0 else "Scroll up")
    via = "uia"
    after = None
    if mode in {"auto", "uia"}:
        await asyncio.to_thread(edge.document_scroll, hwnd, pages=amount, youtube=youtube)
        after = await _moved(hwnd, before.percent, amount, youtube)
    if after is None and mode != "uia":
        if mode in {"auto", "real"} and pause_for_owner(ctx):
            await asyncio.to_thread(user_activity.wait_until_idle)
        x, y = before.point
        if win_api.foreground_window() != hwnd or selector.window_at(x, y) != hwnd:
            raise RuntimeError("The Edge page is covered or lost focus.")
        via = selector.perform("scroll", mode=mode, x=x, y=y, amount=amount * 4)
        after = await _moved(hwnd, before.percent, amount, youtube)
    if after is None:
        raise RuntimeError("The Edge page did not scroll further in that direction.")
    log.info(f"Edge page scrolled via {via}: {before.percent:.1f}% → {after:.1f}%")
    return ToolResult(ok=True, data={"from_percent": before.percent, "to_percent": after,
                                     "via": via})


async def _moved(hwnd: int, prior: float, amount: int, youtube: bool) -> float | None:
    for _ in range(3):
        await asyncio.sleep(0.15)
        after = await asyncio.to_thread(edge.document_scroll, hwnd, youtube=youtube)
        if after and (after.percent - prior) * amount > 0:
            return after.percent
    return None


async def _scroll_landmarks(
    ctx: ToolContext, hwnd: int, amount: int, youtube: bool, mode: str,
) -> ToolResult | None:
    before = await asyncio.to_thread(edge_scroll.viewport, hwnd, youtube=youtube)
    if before is None or mode == "uia":
        return None
    if win_api.foreground_window() != hwnd and not await asyncio.to_thread(
        win_api.activate_window, hwnd,
    ):
        raise RuntimeError("Could not focus the Edge page.")
    await point_before_click(ctx, *before.point, "Scroll Edge page")
    if pause_for_owner(ctx):
        await asyncio.to_thread(user_activity.wait_until_idle)
    x, y = before.point
    if win_api.foreground_window() != hwnd or selector.window_at(x, y) != hwnd:
        raise RuntimeError("The Edge page is covered or lost focus.")
    via = selector.perform("scroll", mode=mode, x=x, y=y, amount=amount)
    for _ in range(3):
        await asyncio.sleep(0.15)
        after = await asyncio.to_thread(edge_scroll.viewport, hwnd, youtube=youtube)
        distance = before.movement(after, amount) if after else None
        if distance is not None:
            log.info(f"Edge page scrolled via {via}: {distance:+.0f} pixels")
            return ToolResult(ok=True, data={"delta_pixels": distance, "via": via})
    raise RuntimeError("Could not verify movement on the Edge page.")


TOOL = ScrollPage()
