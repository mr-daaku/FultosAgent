"""core/lifecycle.py — single-instance lock, DPI awareness, shutdown hooks.

Must run `set_dpi_awareness()` BEFORE any Qt/pyautogui import (15 §5) — main.py
calls it in its first lines.
"""

from __future__ import annotations

import ctypes
import signal
import sys
from collections.abc import Callable
from typing import Any

from fultos.core.errors import SingleInstanceError
from fultos.core.logger import get_logger

log = get_logger("core")

#: Named mutex per 03 §4 (Global namespace so it survives across sessions).
MUTEX_NAME = "Global\\FultosAgent"
_ERROR_ALREADY_EXISTS = 183

_mutex_handle: Any = None
_shutdown_hooks: list[Callable[[], None]] = []


def set_dpi_awareness() -> bool:
    """Set process DPI awareness (per-monitor) — physical pixels everywhere (03 §6).

    Safe to call multiple times and before/after other GUI imports; never raises.
    Returns True if awareness is now set (or was already).
    """
    if sys.platform != "win32":
        return False
    try:
        # 2 = PROCESS_PER_MONITOR_DPI_AWARE (shcore), preferred per 03 §6
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return True
    except Exception:  # noqa: BLE001 — already set / older Windows
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:  # noqa: BLE001
        log.warning("could not set DPI awareness")
        return False


def acquire_single_instance(name: str = MUTEX_NAME) -> bool:
    """Take the single-instance mutex. True = we own it, False = already running.

    Raises SingleInstanceError only on unexpected OS failure.
    """
    global _mutex_handle
    if sys.platform != "win32":
        return True
    if _mutex_handle is not None:
        return True  # already held by us
    ctypes.windll.kernel32.SetLastError(0)
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, name)
    if not handle:
        raise SingleInstanceError(
            f"CreateMutex failed for '{name}' (winerror={ctypes.windll.kernel32.GetLastError()})"
        )
    if ctypes.windll.kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        ctypes.windll.kernel32.CloseHandle(handle)
        log.warning(f"another instance holds mutex '{name}' — refusing to start")
        return False
    _mutex_handle = handle
    log.info(f"single-instance mutex acquired: {name}")
    return True


def release_single_instance() -> None:
    """Release the mutex if we hold it (called on graceful shutdown)."""
    global _mutex_handle
    if _mutex_handle is not None and sys.platform == "win32":
        ctypes.windll.kernel32.CloseHandle(_mutex_handle)
        _mutex_handle = None
        log.info("single-instance mutex released")


def add_shutdown_hook(hook: Callable[[], None]) -> None:
    """Register a cleanup function (stop channels, close DB, hide overlay)."""
    if hook not in _shutdown_hooks:
        _shutdown_hooks.append(hook)


def shutdown() -> None:
    """Run shutdown hooks in registration order; one failure never stops the rest."""
    log.info("shutdown: running hooks")
    while _shutdown_hooks:
        hook = _shutdown_hooks.pop()  # reverse order: last registered runs first
        try:
            hook()
        except Exception as exc:  # noqa: BLE001
            log.error(f"shutdown hook {getattr(hook, '__name__', hook)} failed: {exc}")
    release_single_instance()


def install_signal_handlers() -> None:
    """Route SIGINT/SIGTERM to shutdown() (Ctrl+C in --debug). Best effort."""
    def _handler(signum: int, _frame: Any) -> None:
        log.info(f"signal {signum} received")
        shutdown()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handler)
        except (ValueError, OSError):  # not main thread / unsupported
            pass
