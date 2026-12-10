"""Open a named app from Windows Start with the virtual cursor."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
from fultos.drivers.input.base import InputError
from fultos.drivers.windows import builtin_apps, edge, open_paths, start_menu, win_api, win_state
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    click_feedback,
    input_mode,
    pause_for_owner,
    point_before_click,
    show_intent,
)

T = TypeVar("T")


class OpenAppParams(BaseModel):
    app_path: str = Field(
        ..., min_length=1, max_length=500,
        description='App name ("notepad"), full path, document, or URL',
    )
    args: list[str] = Field(default_factory=list,
                            description="Extra arguments for the app")


class OpenApp(Tool[OpenAppParams]):
    name = "windows.open_app"
    description = (
        "Focus a matching open app or use Start with visible clicks when it is closed. "
        "Use app names like 'Visual Studio Code' and 'Notepad' for desktop actions. "
        "An explicitly requested full path, document, or URL can also be opened."
    )
    risk = Risk.MEDIUM
    Params = OpenAppParams
    timeout_s = 20

    async def run(self, args: OpenAppParams, ctx: ToolContext) -> ToolResult:
        target = args.app_path.strip()
        extra = [str(a) for a in args.args]
        explicit = "\\" in target or "/" in target or os.path.isfile(target)
        try:
            if target.lower().startswith(("https://", "http://")):
                await asyncio.to_thread(edge.open_url, target)
                return ToolResult(ok=True, data={"launched": target, "via": "Microsoft Edge"})
            if explicit:
                is_folder = os.path.isdir(target)
                if not extra and (existing := await asyncio.to_thread(
                    open_paths.find, target, folder=is_folder,
                )):
                    return await _reuse(ctx, target, existing)
                show_intent(ctx)
                await asyncio.to_thread(_launch, target, extra)
                data = {"launched": target, "args": extra}
                if is_folder:
                    data["folder"] = os.path.basename(os.path.normpath(target))
                return ToolResult(ok=True, data=data)
            if extra:
                raise ValueError("args only apply to an explicit existing file")
            target = start_menu.app_name(target)
            if windows := await asyncio.to_thread(start_menu.open_windows, target):
                return await _reuse(ctx, target, windows[0])
            if await asyncio.to_thread(builtin_apps.launch, target):
                if existing := await _wait_for(lambda: _first_window(target), 4):
                    opened = await _reuse(ctx, target, existing)
                    if opened.ok:
                        opened.data.update(reused=False, via="Windows app registration")
                    return opened
                raise OSError("Windows did not expose the launched app window")
            title = await _open_from_start(ctx, target)
        except OSError as exc:
            return ToolResult(ok=False,
                              error=f"cannot launch {target!r}: {exc}")
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.info(f"windows.open_app {target!r} args={extra}")
        return ToolResult(
            ok=True, data={"launched": target, "window": title, "via": "Windows Start"}
        )


async def _reuse(ctx: ToolContext, target: str, existing: tuple[int, str]) -> ToolResult:
    hwnd, title = existing
    if point := win_state.overlay_target(hwnd):
        show_intent(ctx, *point)
    if win_api.foreground_window() != hwnd and not await asyncio.to_thread(
        win_api.activate_window, hwnd,
    ):
        return ToolResult(ok=False, error=f"{target} is open. Windows refused to focus it.")
    if ctx.log:
        ctx.log.info(f"windows.open_app reused existing hwnd={hwnd}")
    return ToolResult(ok=True, data={"window": title, "hwnd": hwnd, "reused": True})


def _first_window(target: str) -> tuple[int, str] | None:
    return next(iter(start_menu.open_windows(target)), None)


async def _wait_for(find: Callable[[], T | None], seconds: float) -> T | None:
    loop = asyncio.get_running_loop()
    until = loop.time() + seconds
    while loop.time() < until:
        found = await asyncio.to_thread(find)
        if found is not None:
            return found
        await asyncio.sleep(0.15)
    return None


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
    title = await _wait_for(lambda: start_menu.visible_window(target), 7)
    if title is None:
        raise OSError("the Start result was clicked but the app window could not be confirmed")
    return title


def _launch(target: str, extra: list[str]) -> None:
    """ShellExecute the target; args only attach to real executables."""
    if extra and os.path.isfile(target):
        import subprocess

        subprocess.Popen([target, *extra])  # noqa: S603 — argv list, no shell
        return
    if extra:
        raise ValueError("args only apply when app_path is an existing file")
    os.startfile(target)  # noqa: S605 — not a shell: ShellExecute directly


TOOL = OpenApp()
