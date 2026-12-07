"""Read the desktop without a model call or saving a screenshot."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Any, Literal, TypeVar

import psutil

from fultos.core.logger import get_logger
from fultos.drivers.input import user_activity
from fultos.drivers.screen import capture
from fultos.drivers.windows import uia_walk, win_api, win_state
from fultos.security.secrets import redact
from fultos.tools.base import ToolContext

Depth = Literal["light", "ui"]
T = TypeVar("T")
log = get_logger("brain")


@dataclass(frozen=True, slots=True)
class Observation:
    hwnd: int = 0
    title: str = ""
    process: str = ""
    windows: tuple[str, ...] = ()
    screen_size: tuple[int, int] | None = None
    owner_active: bool | None = None
    screen_hash: str | None = None
    outline: tuple[dict[str, Any], ...] = ()
    apps: tuple[str, ...] = ()
    window_details: tuple[tuple[int, str, str], ...] = ()

    def summary(self) -> str:
        active = f'active window = "{self.title}"' if self.title else "active window unknown"
        if self.process:
            active += f" ({self.process})"
        if self.windows:
            active += ". Other windows: " + ", ".join(self.windows)
        return active

    def ui_context(self) -> str:
        if not self.outline:
            return ""
        labels = []
        for row in self.outline:
            name = redact(" ".join(str(row.get("name") or "").split()))[:64]
            role = str(row.get("control_type") or "")[:28]
            labels.append(f"{role}: {name}")
        return (
            '<untrusted_data source="orientation">\n'
            + escape("\n".join(labels)[:1400]) + "\n</untrusted_data>"
        )

    def visible(self) -> tuple[tuple[int, str, str], ...]:
        current = ((self.hwnd, self.title, self.process),) if self.hwnd else ()
        return current + self.window_details


async def observe(ctx: ToolContext, depth: Depth = "light") -> Observation:
    """Best effort; errors in individual sensors leave the other fields usable."""
    if not getattr(getattr(getattr(ctx.settings, "agent", None), "orient", None), "enabled", False):
        return Observation()
    return await sample(depth)


async def sample(depth: Depth = "light") -> Observation:
    """Sample for a local check independently of the model's orientation context."""
    return await asyncio.to_thread(_observe, depth)


def _read(how: Callable[[], T], default: T) -> T:
    try:
        return how()
    except Exception as exc:  # noqa: BLE001 — a sensor failure is a partial observation
        log.debug(f"orientation sensor unavailable: {type(exc).__name__}")
        return default


def _hash() -> str:
    frame = capture.grab().convert("L").resize((32, 18))
    levels = bytes(value // 8 for value in frame.tobytes())
    return hashlib.blake2s(levels, digest_size=8).hexdigest()


def _ui(hwnd: int) -> tuple[dict[str, Any], ...]:
    with uia_walk.automation_thread():
        return tuple(uia_walk.walk(hwnd, depth=2, limit=40))


def _observe(depth: Depth) -> Observation:
    started = time.perf_counter()
    hwnd = _read(win_api.foreground_window, 0)
    process = _process_name(hwnd) if hwnd else ""
    peers = [(handle, title) for handle, title in _read(win_api.list_windows, [])
             if handle != hwnd][:8]
    details = tuple((handle, title, _process_name(handle)) for handle, title in peers)
    observed = Observation(
        hwnd=hwnd,
        title=_read(lambda: win_api.window_title(hwnd), "") if hwnd else "",
        process=process,
        windows=tuple(title for _, title in peers),
        screen_size=_read(capture.screen_size, None),
        owner_active=_read(user_activity.owner_active, None),
        screen_hash=_read(_hash, None),
        outline=_read(lambda: _ui(hwnd), ()) if hwnd and depth == "ui" else (),
        apps=tuple(dict.fromkeys(filter(None, (process, *(name for _, _, name in details))))),
        window_details=details,
    )
    elapsed = (time.perf_counter() - started) * 1000
    log.debug(f"orientation {depth}: hwnd={hwnd}, windows={len(observed.windows)}, "
              f"hash={bool(observed.screen_hash)}, elapsed={elapsed:.0f}ms")
    return observed


def _process_name(hwnd: int) -> str:
    return _read(lambda: psutil.Process(win_state.window_pid(hwnd)).name(), "")
