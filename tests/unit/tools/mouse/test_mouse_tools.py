"""T1.9 — mouse tools: overlay moves FIRST, then the driver chain (09 T1.9)."""

from __future__ import annotations

import pytest

from fultos.drivers.input import selector
from fultos.tools.base import ToolContext
from fultos.tools.mouse import (
    click as click_mod,
)
from fultos.tools.mouse import (
    double_click as double_mod,
)
from fultos.tools.mouse import (
    drag as drag_mod,
)
from fultos.tools.mouse import (
    move as move_mod,
)
from fultos.tools.mouse import (
    right_click as right_mod,
)
from fultos.tools.mouse import (
    scroll as scroll_mod,
)
from tests.fakes.fake_cursor import FakeCursor

ALL = [
    (move_mod, move_mod.MoveParams(x=10, y=20)),
    (click_mod, click_mod.ClickParams(x=10, y=20)),
    (double_mod, double_mod.DoubleClickParams(x=10, y=20)),
    (right_mod, right_mod.RightClickParams(x=10, y=20)),
    (drag_mod, drag_mod.DragParams(x1=0, y1=0, x2=50, y2=60)),
    (scroll_mod, scroll_mod.ScrollParams(x=5, y=6, amount=-3)),
]


@pytest.fixture()
def ordered(monkeypatch: pytest.MonkeyPatch) -> list:
    """Shared event list: cursor events + driver events, in call order."""
    events: list = []

    def fake_perform(action: str, *, mode: str = "auto", pause: bool = False,
                     args: tuple = (), **kwargs) -> str:
        events.append(("perform", action))
        return "postmsg"

    monkeypatch.setattr(selector, "perform", fake_perform)
    return events


@pytest.mark.parametrize(("mod", "params"), ALL, ids=[m.TOOL.name for m, _ in ALL])
async def test_every_mouse_tool_moves_overlay_before_driving(
    mod, params, ordered: list,
) -> None:
    cursor = FakeCursor(ordered)
    result = await mod.TOOL.run(params, ToolContext(task_id="t", cursor=cursor))
    assert result.ok, result.error
    kinds = [e[0] for e in ordered]
    assert kinds[0] == "show", f"{mod.TOOL.name} must surface the overlay first"
    assert "perform" in kinds


async def test_move_and_click_pass_coordinates_to_driver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict = {}

    def fake_perform(action: str, *, mode: str = "auto", pause: bool = False,
                     args: tuple = (), **kwargs) -> str:
        seen.update(action=action, kwargs=kwargs)
        return "uia"

    monkeypatch.setattr(selector, "perform", fake_perform)
    await move_mod.TOOL.run(move_mod.MoveParams(x=11, y=22),
                            ToolContext(task_id="t"))
    assert seen == {"action": "move", "kwargs": {"x": 11, "y": 22}}
    await click_mod.TOOL.run(
        click_mod.ClickParams(x=1, y=2, button="right", clicks=2),
        ToolContext(task_id="t"),
    )
    assert seen["action"] == "click"
    assert seen["kwargs"]["button"] == "right" and seen["kwargs"]["clicks"] == 2


async def test_drag_passes_endpoints_and_scroll_passes_amount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, dict]] = []

    def fake_perform(action: str, *, mode: str = "auto", pause: bool = False,
                     args: tuple = (), **kwargs) -> str:
        seen.append((action, kwargs))
        return "sendinput"

    monkeypatch.setattr(selector, "perform", fake_perform)
    await drag_mod.TOOL.run(drag_mod.DragParams(x1=1, y1=2, x2=3, y2=4),
                            ToolContext(task_id="t"))
    await scroll_mod.TOOL.run(scroll_mod.ScrollParams(x=9, y=8, amount=5),
                              ToolContext(task_id="t"))
    assert seen[0][0] == "drag"
    # tool maps x1,y1,x2,y2 → driver x0,y0,x1,y1
    assert (seen[0][1]["x0"], seen[0][1]["y0"]) == (1, 2)
    assert (seen[0][1]["x1"], seen[0][1]["y1"]) == (3, 4)
    assert seen[1] == ("scroll", {"x": 9, "y": 8, "amount": 5})


async def test_driver_error_becomes_tool_result_not_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_a, **_kw) -> str:
        raise RuntimeError("all drivers refused")

    monkeypatch.setattr(selector, "perform", boom)
    result = await click_mod.TOOL.run(click_mod.ClickParams(x=0, y=0),
                                      ToolContext(task_id="t"))
    assert result.ok is False and "refused" in result.error


async def test_no_cursor_overlay_still_works() -> None:
    """A missing overlay must never break the tool (03 §4 degrade path)."""
    result = await move_mod.TOOL.run(move_mod.MoveParams(x=1, y=2),
                                     ToolContext(task_id="t"))
    assert result.ok is True  # cursor=None → show_intent is a no-op


def test_risk_levels_match_policy_table() -> None:
    """11 §3: click/type = MEDIUM, move/scroll = LOW."""
    assert int(move_mod.TOOL.risk) == 1
    assert int(scroll_mod.TOOL.risk) == 1
    for mod in (click_mod, double_mod, right_mod, drag_mod):
        assert int(mod.TOOL.risk) == 2
