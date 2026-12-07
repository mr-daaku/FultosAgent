"""T1.7 — drivers/input/base.py: the 03 §6 driver contract + errors."""

from __future__ import annotations

import pytest

from fultos.drivers.input.base import InputDriver, InputError, Unsupported


class Dummy(InputDriver):
    name = "dummy"


def test_default_actions_raise_unsupported() -> None:
    driver = Dummy()
    with pytest.raises(Unsupported):
        driver.move(0, 0)
    with pytest.raises(Unsupported):
        driver.click(0, 0)
    with pytest.raises(Unsupported):
        driver.drag(0, 0, 1, 1)
    with pytest.raises(Unsupported):
        driver.scroll(0, 0, 1)
    with pytest.raises(Unsupported):
        driver.type_text("x")
    with pytest.raises(Unsupported):
        driver.press_key("enter")
    with pytest.raises(Unsupported):
        driver.hotkey("ctrl", "c")


def test_driver_class_defaults() -> None:
    assert Dummy.name == "dummy"
    assert Dummy.background is False  # only the background-capable ones opt in
    assert issubclass(Unsupported, Exception) and issubclass(InputError, Exception)


def test_unsupported_message_names_driver_and_action() -> None:
    with pytest.raises(Unsupported, match="dummy: click"):
        Dummy().click(1, 2)
