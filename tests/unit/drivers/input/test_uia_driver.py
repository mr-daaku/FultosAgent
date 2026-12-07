"""T1.7 — drivers/input/uia_driver.py: Invoke without moving the real mouse."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fultos.drivers.input import uia_driver as ui
from fultos.drivers.input.base import Unsupported


class FakeWrapper:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.invoked = 0

    def invoke(self) -> None:
        if self.fail:
            raise RuntimeError("NoPatternError")
        self.invoked += 1


def test_click_invokes_element_without_mouse(monkeypatch: pytest.MonkeyPatch) -> None:
    wrapper = FakeWrapper()
    info = SimpleNamespace(class_name="Button", element=object())
    monkeypatch.setattr(ui, "_element_at", lambda x, y: info)
    monkeypatch.setattr(ui, "_wrapper", lambda i: wrapper)
    ui.UIADriver().click(10, 20)
    assert wrapper.invoked == 1  # Invoke pattern — cursor never moves (03 §6)


def test_missing_element_falls_through(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui, "_element_at", lambda x, y: None)
    with pytest.raises(Unsupported, match="no element"):
        ui.UIADriver().click(1, 2)


def test_element_without_invoke_pattern_falls_through(monkeypatch: pytest.MonkeyPatch) -> None:
    info = SimpleNamespace(class_name="Pane", element=object())
    monkeypatch.setattr(ui, "_element_at", lambda x, y: info)
    monkeypatch.setattr(ui, "_wrapper", lambda i: FakeWrapper(fail=True))
    with pytest.raises(Unsupported, match="cannot invoke"):
        ui.UIADriver().click(1, 2)


def test_only_single_left_click_is_supported() -> None:
    with pytest.raises(Unsupported, match="single left"):
        ui.UIADriver().click(1, 2, button="right")
    with pytest.raises(Unsupported, match="single left"):
        ui.UIADriver().click(1, 2, clicks=2)


def test_element_at_is_read_only_and_safe() -> None:
    info = ui._element_at(960, 540)  # live UIA query, no input side effects
    assert info is None or hasattr(info, "class_name")
