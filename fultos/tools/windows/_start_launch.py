"""Use the existing Start UI route for a foreground application launch."""

from __future__ import annotations

import asyncio

from fultos.core import latency
from fultos.drivers.input import selector
from fultos.drivers.input.base import InputError
from fultos.drivers.ui.events import appeared as _wait_for
from fultos.drivers.windows import start_menu
from fultos.tools.base import (
    ToolContext,
    click_feedback,
    input_mode,
    pause_for_owner,
    point_before_click,
)


async def _click(
    ctx: ToolContext, point: tuple[int, int], label: str, *, activate: bool = False
) -> None:
    x, y = point
    await point_before_click(ctx, x, y, label)
    mode = input_mode(ctx)
    if mode == "auto" and activate:
        mode = "real"  # Search's Open control must receive an actual mouse click.
    try:
        await asyncio.to_thread(
            selector.perform, "click", mode="uia" if mode == "auto" else mode,
            pause=pause_for_owner(ctx), x=x, y=y,
        )
    except InputError:
        if mode != "auto":
            raise
        await asyncio.to_thread(
            selector.perform, "click", mode="real", pause=pause_for_owner(ctx), x=x, y=y,
        )
    click_feedback(ctx, x, y)


def _type_in_search(target: str) -> None:
    if start_menu.active_surface() is None:
        raise OSError("Windows Search lost focus")
    selector.perform("hotkey", mode="real", args=("ctrl", "a"))
    selector.perform("type_text", mode="real", text=target)


async def _open_from_start(ctx: ToolContext, target: str) -> str:
    if not target or any(ch in target for ch in "\r\n\t"):
        raise ValueError("Use a single app name")
    hwnd = await asyncio.to_thread(start_menu.active_surface)
    if hwnd is None:
        button = await asyncio.to_thread(start_menu.start_button)
        if button is None:
            # Show an auto-hidden taskbar so its Start button can be clicked.
            await asyncio.to_thread(selector.perform, "hotkey", mode="real", args=("win", "t"))
            button = await _wait_for(start_menu.start_button, 1)
        if button is not None:
            await _click(ctx, button, "Start")
            hwnd = await _wait_for(start_menu.active_surface, 1.5)
    if hwnd is None:
        await asyncio.to_thread(selector.perform, "hotkey", mode="real", args=("win", "s"))
        hwnd = await _wait_for(start_menu.active_surface, 2)
    if hwnd is None:
        raise OSError("Start menu did not open")
    box = await asyncio.to_thread(start_menu.search_box, hwnd)
    if box:
        await _click(ctx, box, "Search")
        await asyncio.sleep(0.25)
    if ctx.cursor is not None:
        ctx.cursor.state("typing")
    await asyncio.to_thread(_type_in_search, target)
    point = await _wait_for(lambda: start_menu.app_result(target), 4.5)
    if point is None:
        raise OSError("no matching app appeared in Windows Search")
    await _click(ctx, point, target, activate=True)
    with latency.measure("app_load", "Windows app"):
        title = await _wait_for(lambda: start_menu.visible_window(target), 7)
    if title is None:
        raise OSError("the Start result was clicked but the app window could not be confirmed")
    return title
