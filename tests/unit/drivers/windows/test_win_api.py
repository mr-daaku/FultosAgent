"""T1.3 — drivers/windows/win_api: DPI awareness, window find/rect (03 §6, 15 §2)."""

from __future__ import annotations

from pathlib import Path

from fultos.drivers.windows import win_api


def test_set_dpi_awareness_is_idempotent_and_never_raises() -> None:
    win_api.set_dpi_awareness()  # twice — second call must not blow up
    win_api.set_dpi_awareness()


def test_find_window_by_class_shell_tray() -> None:
    # Progman (desktop window) always exists on an interactive Windows session
    hwnd = win_api.find_window(class_name="Progman")
    assert hwnd is None or isinstance(hwnd, int)
    if hwnd:
        assert isinstance(win_api.window_title(hwnd), str)
        assert win_api.rect(hwnd) is not None


def test_x64_prototypes_declared_for_window_apis() -> None:
    """Live bug: no argtypes/restype → HWND truncated to 32 bits → 0 windows."""
    assert win_api.user32.EnumWindows.argtypes
    assert win_api.user32.EnumWindows.restype is not None
    assert win_api.user32.IsWindowVisible.argtypes
    assert win_api.user32.GetWindowTextW.argtypes
    assert win_api.user32.GetWindowTextW.restype is not None


def test_callback_exception_does_not_abort_enumeration() -> None:
    """A raising callback must be logged + skipped, never end the walk early."""
    visible = len(win_api.list_windows())
    calls: list[int] = []

    def boom(hwnd: int) -> bool:
        calls.append(hwnd)
        raise ValueError(f"bad hwnd {hwnd}")

    win_api._enum_windows(boom)  # must not raise out of ctypes
    assert len(calls) >= visible  # kept walking past every visible window
    log = (Path(__file__).resolve().parents[4] / "logs" / "winapi.log")
    if log.is_file():
        assert "EnumWindows callback failed" in log.read_text(encoding="utf-8")


def test_list_windows_returns_titled_entries() -> None:
    windows = win_api.list_windows()
    assert isinstance(windows, list)
    assert windows, "interactive session must expose at least the desktop window"
    for hwnd, title in windows:
        assert isinstance(hwnd, int) and hwnd > 0 and title.strip()
        assert win_api.is_visible(hwnd)  # every entry really is visible


def test_find_window_no_match_returns_none() -> None:
    assert win_api.find_window(title="zzz-no-such-window-zzz") is None
    assert win_api.find_window() is None  # neither title nor class


def test_client_size_and_rect_of_missing_window() -> None:
    assert win_api.rect(0) is None       # invalid hwnd → None, no exception
    assert win_api.client_size(0) is None
    assert win_api.window_title(0) == ""
    assert win_api.is_visible(0) is False
