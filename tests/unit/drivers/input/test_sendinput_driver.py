"""T1.7 — drivers/input/sendinput_driver.py: SendInput batches, VK map, coords."""

from __future__ import annotations

import pytest

from fultos.drivers.input import sendinput_driver as si
from fultos.drivers.input.base import InputError, Unsupported


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[list[si.INPUT]]:
    """Capture every `_emit` batch; no real input ever reaches Windows."""
    batches: list[list[si.INPUT]] = []
    monkeypatch.setattr(si, "_emit", lambda inputs: batches.append(list(inputs)))
    monkeypatch.setattr(si.monitors, "virtual_bounds", lambda: (0, 0, 1920, 1080))
    return batches


def test_abs_coords_map_screen_edges_to_full_range() -> None:
    assert si._abs_coords(0, 0) == (0, 0)
    assert si._abs_coords(1919, 1079) == (65535, 65535)
    cx, cy = si._abs_coords(960, 540)
    assert abs(cx - 32767) <= 50 and abs(cy - 32767) <= 50  # ≈ screen centre


def test_move_uses_absolute_virtual_desktop(captured: list[list[si.INPUT]]) -> None:
    si.SendInputDriver().move(960, 540)
    (inputs,) = captured
    assert len(inputs) == 1 and inputs[0].type == si.INPUT_MOUSE
    flags = inputs[0].mi.dwFlags
    assert flags & si.MOUSEEVENTF_ABSOLUTE and flags & si.MOUSEEVENTF_VIRTUALDESK
    assert flags & si.MOUSEEVENTF_MOVE
    dx, dy = inputs[0].mi.dx, inputs[0].mi.dy
    assert abs(dx - 32767) <= 50 and abs(dy - 32767) <= 50  # ≈ screen centre


def test_click_batches_move_down_up(captured: list[list[si.INPUT]]) -> None:
    si.SendInputDriver().click(10, 20, button="left", clicks=2)
    (inputs,) = captured
    flags = [i.mi.dwFlags for i in inputs]
    assert flags[0] & si.MOUSEEVENTF_MOVE
    assert flags[1] & si.MOUSEEVENTF_LEFTDOWN and flags[2] & si.MOUSEEVENTF_LEFTUP
    assert flags[3] & si.MOUSEEVENTF_LEFTDOWN and flags[4] & si.MOUSEEVENTF_LEFTUP


def test_right_click_and_scroll(captured: list[list[si.INPUT]]) -> None:
    si.SendInputDriver().click(1, 2, button="right")
    assert captured[-1][1].mi.dwFlags & si.MOUSEEVENTF_RIGHTDOWN
    si.SendInputDriver().scroll(1, 2, amount=3)
    wheel = captured[-1][-1]
    assert wheel.mi.dwFlags & si.MOUSEEVENTF_WHEEL
    assert wheel.mi.mouseData == (-3 * si.WHEEL_DELTA) & 0xFFFFFFFF


def test_unknown_button_is_unsupported() -> None:
    with pytest.raises(Unsupported):
        si.SendInputDriver().click(0, 0, button="nope")  # type: ignore[arg-type]


def test_type_text_sends_unicode_pairs_and_newline_as_enter(
    captured: list[list[si.INPUT]],
) -> None:
    si.SendInputDriver().type_text("H\n")
    (inputs,) = captured
    assert len(inputs) == 4  # H down/up + enter down/up
    assert inputs[0].ki.wScan == ord("H") and inputs[0].ki.dwFlags & si.KEYEVENTF_UNICODE
    assert inputs[1].ki.dwFlags & si.KEYEVENTF_KEYUP
    assert inputs[2].ki.wVk == si.vk_for("enter")  # newline submits (03 §6)


def test_press_key_and_hotkey_order(captured: list[list[si.INPUT]]) -> None:
    si.SendInputDriver().press_key("enter")
    down, up = captured[-1]
    assert down.ki.wVk == 13 and not down.ki.dwFlags
    assert up.ki.wVk == 13 and up.ki.dwFlags & si.KEYEVENTF_KEYUP

    si.SendInputDriver().hotkey("ctrl", "c")
    keys = [(i.ki.wVk, bool(i.ki.dwFlags & si.KEYEVENTF_KEYUP)) for i in captured[-1]]
    assert keys == [(17, False), (67, False), (67, True), (17, True)]  # chord holds ctrl


def test_vk_for_rejects_unknown_key() -> None:
    assert si.vk_for("ENTER") == 13 and si.vk_for("f5") == 0x74
    with pytest.raises(InputError, match="unknown key"):
        si.vk_for("banana")


def test_drag_batches_move_down_interpolated_path_up(
    captured: list[list[si.INPUT]],
) -> None:
    si.SendInputDriver().drag(0, 0, 100, 50, steps=4)
    (inputs,) = captured
    flags = [i.mi.dwFlags for i in inputs]
    assert flags[0] & si.MOUSEEVENTF_MOVE  # start point
    assert flags[1] & si.MOUSEEVENTF_LEFTDOWN  # press
    assert flags[-1] & si.MOUSEEVENTF_LEFTUP  # release
    path = [(i.mi.dx, i.mi.dy) for i in inputs[2:-1]]
    assert len(path) == 4  # steps interpolated to the target
    assert path[-1] == si._abs_coords(100, 50)  # ends exactly on target
    downs = sum(1 for f in flags if f & si.MOUSEEVENTF_LEFTDOWN)
    ups = sum(1 for f in flags if f & si.MOUSEEVENTF_LEFTUP)
    assert downs == 1 and ups == 1  # one press, one release
