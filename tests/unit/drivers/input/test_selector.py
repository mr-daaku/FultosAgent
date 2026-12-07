"""T1.7 — drivers/input/selector.py: chain order, fallbacks, pause, "via" log."""

from __future__ import annotations

from pathlib import Path

import pytest

from fultos.drivers.input import selector
from fultos.drivers.input.base import InputDriver, InputError, Unsupported

ROOT = Path(__file__).resolve().parents[4]


class FakeDriver(InputDriver):
    """Records calls; `fail=True` refuses every action."""

    def __init__(self, name: str, *, fail: bool = False) -> None:
        self.name = name
        self.fail = fail
        self.calls: list[tuple[str, dict]] = []

    def _do(self, action: str, kwargs: dict) -> None:
        self.calls.append((action, kwargs))
        if self.fail:
            raise Unsupported(f"{self.name}: nope")

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        self._do("click", {"x": x, "y": y, "button": button, "clicks": clicks})

    def type_text(self, text: str) -> None:
        self._do("type_text", {"text": text})

    def hotkey(self, *keys: str) -> None:
        self._do("hotkey", {"args": keys})


@pytest.fixture
def chain(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeDriver]:
    monkeypatch.setattr(selector, "window_at", lambda x, y: 0)
    drivers = {
        "uia": FakeDriver("uia", fail=True),
        "postmsg": FakeDriver("postmsg"),
        "sendinput": FakeDriver("sendinput"),
    }
    monkeypatch.setattr(selector, "DRIVERS", drivers)
    return drivers


def test_auto_walks_the_03_6_order_until_one_works(chain: dict[str, FakeDriver]) -> None:
    used = selector.perform("click", mode="auto", x=1, y=2)
    assert used == "postmsg"  # uia refused → postmsg did it → sendinput untouched
    assert chain["uia"].calls and chain["postmsg"].calls
    assert not chain["sendinput"].calls


def test_first_driver_wins_when_it_works(chain: dict[str, FakeDriver]) -> None:
    chain["uia"].fail = False
    assert selector.perform("click", mode="auto", x=1, y=2) == "uia"
    assert not chain["postmsg"].calls and not chain["sendinput"].calls


def test_explicit_modes_run_exactly_one_driver(chain: dict[str, FakeDriver]) -> None:
    chain["uia"].fail = False  # each explicit mode runs exactly its driver
    assert selector.perform("click", mode="real", x=1, y=2) == "sendinput"
    assert not chain["uia"].calls and not chain["postmsg"].calls
    assert selector.perform("type_text", mode="uia", text="hi") == "uia"
    assert selector.perform("type_text", mode="postmsg", text="hi") == "postmsg"


def test_every_driver_refusing_raises_input_error(chain: dict[str, FakeDriver]) -> None:
    for driver in chain.values():
        driver.fail = True
    with pytest.raises(InputError, match="failed"):
        selector.perform("click", mode="auto", x=1, y=2)


def test_unknown_mode_falls_back_to_auto(chain: dict[str, FakeDriver]) -> None:
    assert selector.chain_for("banana") == selector.CHAINS["auto"]


def test_auto_scroll_targets_chromium_with_real_input(
    chain: dict[str, FakeDriver], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import win32gui

    calls: list[tuple[int, int, int]] = []
    monkeypatch.setattr(selector, "window_at", lambda x, y: 42)
    monkeypatch.setattr(win32gui, "GetClassName", lambda hwnd: "Chrome_WidgetWin_1")

    def scroll(x: int, y: int, amount: int) -> None:
        calls.append((x, y, amount))

    monkeypatch.setattr(chain["sendinput"], "scroll", scroll)
    monkeypatch.setattr(chain["postmsg"], "scroll", scroll)
    assert selector.perform("scroll", x=1, y=2, amount=3) == "sendinput"
    assert selector.perform("scroll", mode="postmsg", x=1, y=2, amount=-3) == "postmsg"
    assert calls == [(1, 2, 3), (1, 2, -3)]


def test_shutdown_while_waiting_for_owner_suppresses_input(
    chain: dict[str, FakeDriver], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Event

    stopping = Event()
    monkeypatch.setattr(selector.user_activity, "wait_until_idle", stopping.set)
    token = selector.shutdown_event.set(stopping)
    try:
        with pytest.raises(InputError, match="shutdown"):
            selector.perform("click", mode="real", pause=True, x=1, y=2)
    finally:
        selector.shutdown_event.reset(token)
    assert not chain["sendinput"].calls
    assert selector.perform("click", mode="banana", x=1, y=2) == "postmsg"


def test_auto_keys_use_foreground_when_uia_cannot_type(chain: dict[str, FakeDriver]) -> None:
    assert selector.perform("type_text", text="hello") == "sendinput"
    assert selector.perform("hotkey", args=("ctrl", "s")) == "sendinput"
    assert not chain["postmsg"].calls


def test_pause_waits_only_before_the_real_mouse(
    chain: dict[str, FakeDriver], monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[str] = []
    monkeypatch.setattr(
        selector.user_activity, "wait_until_idle", lambda **kw: waits.append("wait") or True
    )
    selector.perform("click", mode="real", x=1, y=2, pause=True)
    assert waits == ["wait"]  # 03 §6: pause when owner is active

    selector.perform("click", mode="real", x=1, y=2, pause=False)
    selector.perform("type_text", mode="real", text="x", pause=True)
    assert waits == ["wait"]  # no pause for typing or when pause is off


def test_success_logs_via_into_mouse_log(chain: dict[str, FakeDriver]) -> None:
    selector.perform("click", mode="auto", x=5, y=6)
    content = (ROOT / "logs" / "mouse.log").read_text(encoding="utf-8")
    assert "click via postmsg" in content  # 15 §3: mouse.log ("via …")


def test_positional_args_reach_variadic_driver_methods(
    chain: dict[str, FakeDriver],
) -> None:
    # hotkey(*keys) cannot be expressed as kwargs — perform takes `args`
    used = selector.perform("hotkey", mode="postmsg", args=("ctrl", "c"))
    assert used == "postmsg"
    action, kwargs = chain["postmsg"].calls[0]
    assert action == "hotkey" and kwargs == {"args": ("ctrl", "c")}


def test_drag_is_part_of_the_chain(chain: dict[str, FakeDriver]) -> None:
    class Dragging(FakeDriver):
        def drag(self, x0: int, y0: int, x1: int, y1: int, steps: int = 12) -> None:
            self._do("drag", {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "steps": steps})

    chain["postmsg"] = Dragging("postmsg")  # fixture dict IS selector.DRIVERS
    used = selector.perform("drag", mode="postmsg", x0=1, y0=2, x1=3, y1=4)
    assert used == "postmsg"
    assert chain["postmsg"].calls[0][0] == "drag"
