"""T1.9 — keyboard tools: overlay first, driver chain, typed errors (09 T1.9)."""

from __future__ import annotations

import pytest

from fultos.drivers.input import selector
from fultos.tools.base import ToolContext
from fultos.tools.keyboard import hotkey as hotkey_mod
from fultos.tools.keyboard import press_key as press_mod
from fultos.tools.keyboard import type_text as type_mod
from tests.fakes.fake_cursor import FakeCursor


@pytest.fixture()
def recorder(monkeypatch: pytest.MonkeyPatch) -> list:
    """Records (event…) in call order: cursor surface + driver action."""
    events: list = []

    def fake_perform(action: str, *, mode: str = "auto", pause: bool = False,
                     args: tuple = (), **kwargs) -> str:
        events.append(("perform", action, args, kwargs))
        return "postmsg"

    monkeypatch.setattr(selector, "perform", fake_perform)
    return events


async def test_type_text_surfaces_overlay_then_types(recorder: list) -> None:
    cursor = FakeCursor(recorder)
    result = await type_mod.TOOL.run(
        type_mod.TypeTextParams(text="hello"), ToolContext(task_id="t", cursor=cursor)
    )
    assert result.ok, result.error
    assert recorder[0] == ("show",)
    assert recorder[1] == ("perform", "type_text", (), {"text": "hello"})
    assert result.data["chars"] == 5


async def test_press_key_lowercases_and_reports_via(recorder: list) -> None:
    result = await press_mod.TOOL.run(press_mod.PressKeyParams(key="Enter"),
                                      ToolContext(task_id="t"))
    assert result.ok, result.error
    _kind, action, _args, kwargs = recorder[0]
    assert action == "press_key" and kwargs["key"] == "enter"
    assert result.data == {"key": "enter", "via": "postmsg"}


async def test_hotkey_passes_keys_positionally(recorder: list) -> None:
    result = await hotkey_mod.TOOL.run(
        hotkey_mod.HotkeyParams(keys=["CTRL", "s"]), ToolContext(task_id="t")
    )
    assert result.ok, result.error
    _kind, action, args, _kwargs = recorder[0]
    assert action == "hotkey" and args == ("ctrl", "s")  # perform(args=…)
    assert result.data["keys"] == ["ctrl", "s"]


async def test_unknown_key_is_a_clean_tool_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_a, **_kw) -> str:
        raise ValueError("unknown key: 'banana' (try one of 40 known names)")

    monkeypatch.setattr(selector, "perform", boom)
    result = await press_mod.TOOL.run(press_mod.PressKeyParams(key="banana"),
                                      ToolContext(task_id="t"))
    assert result.ok is False and "unknown key" in result.error


async def test_type_text_rejects_empty_and_huge_input() -> None:
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        type_mod.TypeTextParams(text="")
    with pytest.raises(pydantic.ValidationError):
        type_mod.TypeTextParams(text="x" * 5001)


def test_risks_are_medium_per_policy_table() -> None:
    """11 §3: type/hotkey are MEDIUM (auto + audited in normal mode)."""
    for mod in (type_mod, press_mod, hotkey_mod):
        assert int(mod.TOOL.risk) == 2
