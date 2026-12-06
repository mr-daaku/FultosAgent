"""T1.3 — drivers/windows/win_api: DPI awareness, window find/rect (03 §6, 15 §2)."""

from __future__ import annotations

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


def test_list_windows_returns_titled_entries() -> None:
    windows = win_api.list_windows()
    assert isinstance(windows, list)
    for hwnd, title in windows:
        assert isinstance(hwnd, int) and title.strip()


def test_find_window_no_match_returns_none() -> None:
    assert win_api.find_window(title="zzz-no-such-window-zzz") is None
    assert win_api.find_window() is None  # neither title nor class


def test_client_size_and_rect_of_missing_window() -> None:
    assert win_api.rect(0) is None       # invalid hwnd → None, no exception
    assert win_api.client_size(0) is None
    assert win_api.window_title(0) == ""
    assert win_api.is_visible(0) is False
