"""T1.7 — drivers/input/postmsg_driver.py: posted messages, screen→client."""

from __future__ import annotations

from ctypes import wintypes

import pytest

from fultos.drivers.input import postmsg_driver as pm
from fultos.drivers.input.base import Unsupported


class FakeUser32:
    """Stands in for user32: records posts, translates screen→client."""

    def __init__(self, *, hwnd_at: int = 100, foreground: int = 77,
                 post_ok: bool = True) -> None:
        self.hwnd_at = hwnd_at
        self.foreground = foreground
        self.post_ok = post_ok
        self.posts: list[tuple[int, int, int, int]] = []

    def WindowFromPoint(self, point: pm.POINT) -> int:
        return self.hwnd_at

    def ScreenToClient(self, hwnd: int, ref: object) -> bool:
        point = ref._obj  # ctypes byref → the POINT itself
        point.x, point.y = point.x - 50, point.y - 30
        return True

    def PostMessageW(self, hwnd: object, msg: int, wparam: int, lparam: int) -> bool:
        handle = hwnd.value if isinstance(hwnd, wintypes.HWND) else int(hwnd)
        self.posts.append((int(handle), int(msg), int(wparam), int(lparam)))
        return self.post_ok

    def GetForegroundWindow(self) -> int:
        return self.foreground


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeUser32:
    fake = FakeUser32()
    monkeypatch.setattr(pm, "user32", fake)
    return fake


def test_click_posts_move_down_up_in_client_coords(fake: FakeUser32) -> None:
    pm.PostMsgDriver().click(100, 100, button="left")
    handles = {h for h, _m, _w, _l in fake.posts}
    assert handles == {100}  # everything goes to the window under the point
    msgs = [m for _h, m, _w, _l in fake.posts]
    assert msgs == [pm.WM_MOUSEMOVE, pm.WM_LBUTTONDOWN, pm.WM_LBUTTONUP]
    # screen (100,100) → client (50,70) after the fake's translation:
    expected_lparam = (70 << 16) | 50
    assert all(lp == expected_lparam for _h, _m, _w, lp in fake.posts[1:])


def test_double_and_right_click_post_pairs(fake: FakeUser32) -> None:
    pm.PostMsgDriver().click(1, 2, button="right", clicks=2)
    msgs = [m for _h, m, _w, _l in fake.posts]
    assert msgs.count(pm.WM_RBUTTONDOWN) == 2 and msgs.count(pm.WM_RBUTTONUP) == 2
    with pytest.raises(Unsupported):
        pm.PostMsgDriver().click(1, 2, button="nope")  # type: ignore[arg-type]


def test_no_window_at_point_is_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pm, "user32", FakeUser32(hwnd_at=0))
    with pytest.raises(Unsupported, match="no window"):
        pm.PostMsgDriver().click(5, 5)


def test_post_refusal_falls_through_as_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pm, "user32", FakeUser32(post_ok=False))
    with pytest.raises(Unsupported, match="refused"):
        pm.PostMsgDriver().move(5, 5)


def test_type_text_posts_chars_to_foreground(fake: FakeUser32) -> None:
    pm.PostMsgDriver().type_text("ab")
    chars = [(w, lp) for _h, m, w, lp in fake.posts if m == pm.WM_CHAR]
    assert chars == [(ord("a"), 1), (ord("b"), 1)]
    assert {h for h, _m, _w, _l in fake.posts} == {77}  # foreground window


def test_press_key_and_hotkey_use_keydown_up(fake: FakeUser32) -> None:
    pm.PostMsgDriver().press_key("enter")
    msgs = [m for _h, m, _w, _l in fake.posts]
    assert msgs == [pm.WM_KEYDOWN, pm.WM_KEYUP]
    down_lparam = fake.posts[0][3]
    assert down_lparam & 0xC0000000 == 0 and fake.posts[1][3] & 0xC0000000

    pm.PostMsgDriver().hotkey("ctrl", "c")
    hot = [(m, w) for _h, m, w, _l in fake.posts[2:]]
    assert hot == [(pm.WM_KEYDOWN, 17), (pm.WM_KEYDOWN, 67),
                   (pm.WM_KEYUP, 67), (pm.WM_KEYUP, 17)]  # ctrl held down


@pytest.mark.parametrize(("amount", "delta"), [(1, -120), (-1, 120), (50, -1200)])
def test_scroll_wheel_delta_in_high_word(fake: FakeUser32, amount: int, delta: int) -> None:
    pm.PostMsgDriver().scroll(100, 100, amount=amount)
    wheel = next(p for p in fake.posts if p[1] == pm.WM_MOUSEWHEEL)
    _h, _m, wparam, lparam = wheel
    assert wparam >> 16 == delta & 0xFFFF  # signed delta in HIWORD
    assert lparam == (100 << 16) | 100  # WM_MOUSEWHEEL keeps SCREEN coords


def test_lparam_packs_signed_coords() -> None:
    assert pm._lparam(1, 2) == (2 << 16) | 1
    assert pm._lparam(-1, -1) == 0xFFFFFFFF  # MAKELPARAM keeps both low words
    assert pm._lparam(-1, 1) == 0x0001FFFF  # y high word, x low word


def test_drag_posts_press_path_release_in_one_window(fake: FakeUser32) -> None:
    pm.PostMsgDriver().drag(100, 100, 200, 150, steps=3)
    msgs = [m for _h, m, _w, _l in fake.posts]
    assert msgs[0] == pm.WM_MOUSEMOVE  # go to start
    assert msgs[1] == pm.WM_LBUTTONDOWN  # press
    assert msgs[-1] == pm.WM_LBUTTONUP  # release
    assert msgs.count(pm.WM_MOUSEMOVE) == 4  # start + 3 steps (last = target)
    assert len({h for h, _m, _w, _l in fake.posts}) == 1  # single target window


def test_drag_across_windows_is_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # WindowFromPoint returns a different hwnd for the second coordinate
    fake = FakeUser32()
    real_hwnd_at = pm._hwnd_at

    def split_at(x: int, y: int) -> int:
        return 100 if x < 150 else 200

    monkeypatch.setattr(pm, "user32", fake)
    monkeypatch.setattr(pm, "_hwnd_at", split_at)
    with pytest.raises(Unsupported, match="two windows"):
        pm.PostMsgDriver().drag(100, 100, 200, 150)
    assert real_hwnd_at is not None  # keeps the original helper referenced
