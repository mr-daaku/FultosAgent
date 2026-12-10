"""Open a named app from Windows Start with the virtual cursor."""

from __future__ import annotations

import asyncio
import os

from pydantic import BaseModel, Field

from fultos.core import latency
from fultos.drivers.input import selector as selector
from fultos.drivers.ui.events import appeared as _wait_for
from fultos.drivers.windows import (
    app_index,
    builtin_apps,
    edge,
    open_paths,
    start_menu,
    win_api,
    win_state,
)
from fultos.drivers.windows.builtin_apps import launch_path as _launch
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    show_intent,
)
from fultos.tools.windows._start_launch import _open_from_start


class OpenAppParams(BaseModel):
    app_path: str = Field(
        ..., min_length=1, max_length=500,
        description='App name ("notepad"), full path, document, or URL',
    )
    args: list[str] = Field(default_factory=list, description="Extra arguments for the app")
    focus: bool = Field(True, description="Bring the opened app to the foreground")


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
                    return await _reuse(ctx, target, existing, args.focus)
                show_intent(ctx)
                await asyncio.to_thread(_launch, target, extra)
                data = {"launched": target, "args": extra}
                if is_folder:
                    with latency.measure("app_load", "Explorer folder"):
                        window = await _wait_for(lambda: open_paths.find(target, folder=True), 3)
                    if not window:
                        return ToolResult(ok=False, error="Explorer folder was not verified.")
                    opened = await _reuse(ctx, target, window, args.focus)
                    if not opened.ok:
                        return opened
                    data.update(opened.data, reused=False)
                    data["folder"] = os.path.basename(os.path.normpath(target))
                return ToolResult(ok=True, data=data)
            if extra:
                raise ValueError("args only apply to an explicit existing file")
            target = start_menu.app_name(target)
            if windows := await asyncio.to_thread(start_menu.open_windows, target):
                return await _reuse(ctx, target, windows[0], args.focus)
            if await asyncio.to_thread(builtin_apps.launch, target):
                with latency.measure("app_load", "Windows app"):
                    existing = await _wait_for(lambda: _first_window(target), 4)
                if existing:
                    opened = await _reuse(ctx, target, existing, args.focus)
                    if opened.ok:
                        opened.data.update(reused=False, via="Windows app registration")
                    return opened
                raise OSError("Windows did not expose the launched app window")
            index = ctx.extra.get("installed_apps")
            if isinstance(index, app_index.InstalledApps) and (entry := index.get(target)):
                if window := await asyncio.to_thread(app_index.visible, entry):
                    return await _reuse(ctx, entry.name, window, args.focus)
                await asyncio.to_thread(app_index.launch, entry)
                with latency.measure("app_load", "Registered Windows app"):
                    window = await _wait_for(lambda: app_index.visible(entry), 4)
                if window:
                    return await _reuse(ctx, entry.name, window, args.focus)
                raise OSError("The registered app window could not be verified.")
            if not args.focus:
                raise OSError("This app requires a foreground launch.")
            title = await _open_from_start(ctx, target)
        except OSError as exc:
            return ToolResult(ok=False, error=f"cannot launch {target!r}: {exc}")
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.info(f"windows.open_app {target!r} args={extra}")
        return ToolResult(
            ok=True, data={"launched": target, "window": title, "via": "Windows Start"}
        )


async def _reuse(
    ctx: ToolContext, target: str, existing: tuple[int, str], focus: bool = True,
) -> ToolResult:
    hwnd, title = existing
    if not focus:
        return ToolResult(ok=True, data={"window": title, "hwnd": hwnd, "reused": True})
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


TOOL = OpenApp()
