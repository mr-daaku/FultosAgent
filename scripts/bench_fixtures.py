"""Windows fixtures and an execution boundary for the live benchmark."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fultos.drivers.input.selector import window_at
from fultos.drivers.windows import edge_tabs, start_menu, win_api
from fultos.tools.base import ToolContext, ToolResult
from fultos.tools.registry import ToolRegistry

COMMANDS = (
    "notepad kholo",
    "notepad kholo aur usme hello likho",
    "calculator me 12 guna 7 karo",
    "downloads folder kholo",
    "youtube pe lofi gaana chalao",
    "pause karo",
    "agla gaana",
    "scroll down karo",
    "edge me google kholo aur weather search karo",
    "notepad, calculator aur edge teeno ek saath kholo",
    "volume 30 kar do",
    "screenshot bhejo",
    "is window ko minimize karo",
    "notepad me likho meeting at 5 aur Documents me notes.txt save karo",
    "edge me naya tab kholo aur youtube.com kholo",
    "File Explorer me Documents kholo",
    "calculator kholo aur saath me youtube pe lofi chalao",
    "Save button dabao",
    "File menu kholo aur Save As chuno",
    "Start button dabao",
    "ye window band karo",
    "wo button dabao jispe Settings likha hai",
    "scroll down 3 baar",
    "edge ke teen dots wala menu kholo",
    "notepad band karo bina save kiye",
)
FIXTURE_FILE = "fultos-benchmark-draft.txt"
FIXTURE_CASES = {13, 18, 19, 21, 22, 25}
_MEDIA_CASES = {5, 6, 7, 8, 9, 15, 17, 23, 24}
_READS = {
    "windows.list_windows", "windows.list_processes", "windows.ui_tree", "system.system_info",
    "desktop.snapshot", "desktop.find", "desktop.get", "desktop.wait",
}
_SITES = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
          "google.com", "www.google.com", "bing.com", "www.bing.com"}


@dataclass
class Fixture:
    case: int = 0
    hwnd: int = 0
    denied: int = 0
    tools: list[str] | None = None

    async def prepare(self, case: int, directory: Path) -> None:
        self.case, self.hwnd, self.denied, self.tools = case, 0, 0, []
        if case not in FIXTURE_CASES:
            return
        draft = directory / FIXTURE_FILE
        draft.write_text("Fultos benchmark draft.\n", encoding="utf-8")
        from os import startfile

        startfile(str(draft))
        for _ in range(20):
            self.hwnd = next((hwnd for hwnd, title in start_menu.open_windows("Notepad")
                              if FIXTURE_FILE in title.casefold()), 0)
            if self.hwnd and win_api.foreground_window() == self.hwnd:
                return
            await asyncio.sleep(.1)

    def allows(self, name: str, args: dict[str, Any]) -> bool:
        if name in _READS or name.startswith("meta."):
            return True
        if name == "screen.screenshot":
            return self.case == 12
        if name == "windows.open_app":
            return self._launch_allowed(str(args.get("app_path", ""))) and not args.get("args")
        if name == "windows.notepad_write":
            return self.case in {2, 14} and str(args.get("text", "")).strip() in {
                "hello", "meeting at 5",
            }
        if name.startswith("browser."):
            return self.case in _MEDIA_CASES and (
                name != "browser.open_url" or self._is_public(str(args.get("url", "")))
            )
        if name == "system.volume":
            return self.case == 11
        if name == "windows.calculate":
            return self.case == 3 and (args.get("left"), args.get("operation"),
                                      args.get("right")) == (12, "*", 7)
        if name == "windows.press_control":
            return self._press_allowed(args)
        if name in {"windows.minimize", "windows.close_window"}:
            return (
                (name == "windows.minimize" and self.case == 13)
                or (name == "windows.close_window" and self.case == 21)
            ) and self._fixture_window(args)
        if name == "windows.focus_window":
            return self._fixture_window(args)
        if name.startswith(("mouse.", "keyboard.")) or name == "windows.ui_click":
            return self._input_allowed(name, args)
        return False

    def _input_allowed(self, name: str, args: dict[str, Any]) -> bool:
        hwnd = win_api.foreground_window()
        if self.case == 3 and any(h == hwnd for h, _ in start_menu.open_windows("Calculator")):
            return name == "keyboard.type_text" and str(args.get("text", "")) in {
                "12*7", "12×7", "12*7=", "12", "7",
            } or name == "keyboard.press_key" and str(args.get("key", "")).casefold() in {
                "enter", "multiply", "1", "2", "7", "escape",
            }
        if self.case == 20 and name in {"keyboard.press_key", "keyboard.hotkey"}:
            return args.get("key") == "win" or args.get("keys") == ["win"]
        if self.case in {8, 23} and name == "mouse.scroll":
            x, y = args.get("x"), args.get("y")
            return (isinstance(x, int) and isinstance(y, int) and window_at(x, y) == hwnd
                    and self._is_public(edge_tabs.address(hwnd)))
        if self.case not in {18, 19} or not (self.hwnd and hwnd == self.hwnd):
            return False
        if name.startswith("mouse.") and name != "mouse.move":
            x, y = args.get("x"), args.get("y")
            return isinstance(x, int) and isinstance(y, int) and window_at(x, y) == hwnd
        if name == "windows.ui_click":
            return self._fixture_window(args) and str(args.get("name", "")).casefold() in {
                "file", "save", "save as",
            }
        return name == "keyboard.hotkey" and args.get("keys") in [
            ["ctrl", "s"], ["ctrl", "shift", "s"], ["alt", "f"],
        ]

    def _press_allowed(self, args: dict[str, Any]) -> bool:
        label = str(args.get("name", "")).casefold()
        if self.case == 20:
            return args.get("app") == "Taskbar" and label == "start"
        if self.case == 24:
            return args.get("app") == "Microsoft Edge" and label == "settings and more"
        return (self.case in {18, 19, 22} and self.hwnd == win_api.foreground_window()
                and FIXTURE_FILE in win_api.window_title(self.hwnd).casefold()
                and not args.get("app") and not args.get("hwnd")
                and label in {"file", "save", "save as", "settings"})

    def _fixture_window(self, args: dict[str, Any]) -> bool:
        if not self.hwnd or FIXTURE_FILE not in win_api.window_title(self.hwnd).casefold():
            return False
        title = str(args.get("title", "")).casefold()
        return args.get("hwnd") == self.hwnd or FIXTURE_FILE in title

    @staticmethod
    def _is_public(url: str) -> bool:
        return urlsplit(url).hostname in _SITES

    def _launch_allowed(self, target: str) -> bool:
        aliases = {"notepad", "calculator", "calc", "edge", "microsoft edge", "file explorer",
                   "explorer"}
        if target.casefold() in aliases:
            return True
        if self.case in _MEDIA_CASES and self._is_public(target):
            return True
        if self.case in {4, 16}:
            from fultos.drivers.windows.known_folders import documents, downloads

            allowed = downloads() if self.case == 4 else documents()
            return Path(target).resolve() == allowed.resolve()
        return False


class Boundary:
    """Allow case-scoped mutations after the normal security gate."""

    def __init__(self, inner: ToolRegistry, fixture: Fixture) -> None:
        self.inner, self.fixture = inner, fixture

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def __len__(self) -> int:
        return len(self.inner)

    async def execute(
        self, name: str, args: dict[str, Any], ctx: ToolContext, **kwargs: Any,
    ) -> ToolResult:
        try:
            allowed = await asyncio.to_thread(self.fixture.allows, name, args)
        except (OSError, RuntimeError, ValueError):
            allowed = False
        if not allowed:
            self.fixture.denied += 1
            return ToolResult(ok=False, error="Outside the benchmark's disposable targets.")
        result = await self.inner.execute(name, args, ctx, **kwargs)
        if result.ok and self.fixture.tools is not None:
            self.fixture.tools.append(name)
        return result
