"""Open and verify supported Windows Settings pages."""

import asyncio
from typing import Literal

from pydantic import BaseModel

from fultos.drivers.windows import builtin_apps, notepad_editor, start_menu, uia_walk, win_api
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent

_HEADINGS = ("installed apps", "apps & features", "इंस्टॉल किए गए ऐप्स")


class SettingsParams(BaseModel):
    page: Literal["installed_apps"] = "installed_apps"


class OpenSettings(Tool[SettingsParams]):
    name = "windows.open_settings"
    description = "Open the Installed apps list in Windows Settings and verify the page heading."
    risk = Risk.LOW
    Params = SettingsParams
    timeout_s = 9

    async def run(self, args: SettingsParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)
        try:
            hwnd = await asyncio.to_thread(_open)
        except Exception as exc:  # noqa: BLE001 — native errors stay in the task
            return ToolResult(ok=False, error=str(exc))
        if hwnd is None:
            return ToolResult(ok=False, error="Windows Settings did not show Installed apps.")
        return ToolResult(ok=True, data={"page_verified": args.page, "hwnd": hwnd})


def _visible() -> int | None:
    for hwnd, _ in start_menu.open_windows("Settings"):
        if any(uia_walk.contains_text(hwnd, title) for title in _HEADINGS):
            return hwnd
    return None


def _open() -> int | None:
    if hwnd := _visible():
        if win_api.foreground_window() == hwnd or win_api.activate_window(hwnd):
            return hwnd
    builtin_apps.installed_apps()
    return notepad_editor.wait_for(_visible, 5)


TOOL = OpenSettings()
