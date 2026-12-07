"""T1.9 — drivers/windows/win_state.py: minimize/maximize/close/pid lookup."""

from __future__ import annotations

from ctypes import wintypes
from types import SimpleNamespace
from unittest.mock import patch

from fultos.drivers.windows import win_api, win_state


class FakeUser32:
    """Records ShowWindow/PostMessage calls; GetWindowThreadProcessId faked."""

    def __init__(self, pids: dict[int, int] | None = None) -> None:
        self.shows: list[tuple[int, int]] = []
        self.posts: list[tuple[int, int, int, int]] = []
        self.pids = pids or {}

    def ShowWindow(self, hwnd: int, cmd: int) -> int:
        self.shows.append((int(hwnd), int(cmd)))
        return 1

    def PostMessageW(self, hwnd: object, msg: int, wparam: int, lparam: int) -> int:
        handle = hwnd.value if isinstance(hwnd, wintypes.HWND) else int(hwnd)
        self.posts.append((int(handle), int(msg), int(wparam), int(lparam)))
        return 1

    def IsWindowVisible(self, hwnd: int) -> int:
        return 1

    def GetWindowThreadProcessId(self, hwnd: object, ref: object) -> int:
        handle = hwnd.value if isinstance(hwnd, wintypes.HWND) else int(hwnd)
        ref._obj.value = self.pids.get(int(handle), 0)
        return 1


def _install(monkeypatch, fake: FakeUser32, windows: list[int]) -> None:
    monkeypatch.setattr(win_state, "user32", fake)
    monkeypatch.setattr(win_state, "_enum_windows",
                        lambda handler: [handler(h) for h in windows])


def test_minimize_maximize_restore_use_show_window(monkeypatch) -> None:
    fake = FakeUser32()
    _install(monkeypatch, fake, [])
    assert win_state.minimize(10) is True
    assert win_state.maximize(11) is True
    assert win_state.restore(12) is True
    assert fake.shows == [(10, 6), (11, 3), (12, 9)]  # SW_* codes


def test_close_window_posts_wm_close_not_a_kill(monkeypatch) -> None:
    fake = FakeUser32()
    _install(monkeypatch, fake, [])
    assert win_state.close_window(42) is True
    assert fake.posts == [(42, win_state.WM_CLOSE, 0, 0)]  # graceful (11 §3)


def test_windows_for_pid_filters_visible_windows_of_that_process(
    monkeypatch,
) -> None:
    fake = FakeUser32(pids={100: 7, 200: 7, 300: 8})
    _install(monkeypatch, fake, [100, 200, 300])
    assert win_state.windows_for_pid(7) == [100, 200]  # pid 300 belongs elsewhere


def test_overlay_target_is_the_window_center() -> None:
    with patch.object(win_api, "rect", return_value=(100, 100, 300, 200)):
        assert win_state.overlay_target(5) == (200, 150)
    with patch.object(win_api, "rect", return_value=None):
        assert win_state.overlay_target(5) is None


def test_resolve_window_prefers_hwnd_then_title() -> None:
    args = SimpleNamespace(hwnd=99, title_contains="ignored")
    assert win_state.resolve_window(args) == 99
    args = SimpleNamespace(hwnd=None, title_contains="Notepad")
    with patch.object(win_api, "find_window", return_value=55) as finder:
        assert win_state.resolve_window(args) == 55
        finder.assert_called_once_with(title="Notepad")
    args = SimpleNamespace(hwnd=None, title_contains=None)
    assert win_state.resolve_window(args) is None  # nothing to target
