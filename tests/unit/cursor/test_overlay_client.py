"""T1.8 — cursor/overlay_client.py: spawn, drive, restart, degrade (03 §4)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from fultos.core.config import CursorCfg
from fultos.cursor import animator
from fultos.cursor.overlay_client import OverlayClient

ROOT = Path(__file__).resolve().parents[3]
FAKE = [sys.executable, str(ROOT / "tests" / "fakes" / "fake_overlay.py")]


async def until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
    """Poll `predicate` until true (or fail the test on timeout)."""
    async def poll() -> None:
        while not predicate():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout)


@pytest.fixture
def client() -> OverlayClient:
    return OverlayClient(argv=FAKE, ready_timeout=5.0, restart_delay=0.05)


async def test_start_reports_ready(client: OverlayClient) -> None:
    assert await client.start() is True
    assert client.events and client.events[0] == {"evt": "ready"}
    await client.stop()


async def test_commands_reach_the_overlay_and_come_back(
    client: OverlayClient,
) -> None:
    assert await client.start()
    client.show()
    client.move(500, 500)
    client.click(500, 500, "right")
    client.state("thinking")
    client.label("Clicking Save")
    await until(lambda: sum(1 for e in client.events if e.get("evt") == "cmd") >= 5)
    cmds = [e["cmd"] for e in client.events if e.get("evt") == "cmd"]
    assert cmds == ["show", "move", "click", "state", "label"]
    move = next(e for e in client.events if e.get("cmd") == "move")
    duration = animator.move_duration_ms(2**0.5 * 500, "normal")
    assert (move["x"], move["y"], move["ms"], move["curve"]) == (500, 500, duration, "ease")
    assert client._last == (500, 500)  # distance base for the next glide
    await client.stop()


async def test_move_duration_follows_cursor_speed() -> None:
    client = OverlayClient(CursorCfg(speed="normal"), argv=FAKE, ready_timeout=5.0)
    assert await client.start()
    client.move(3000, 0)  # full-desktop distance → top of the 150–400 ms window
    await until(lambda: any(e.get("cmd") == "move" for e in client.events))
    move = next(e for e in client.events if e.get("cmd") == "move")
    assert animator.MIN_MS <= move["ms"] <= animator.MAX_MS
    await client.stop()


async def test_cursor_off_blocks_tool_overlay_commands_until_enabled(client: OverlayClient) -> None:
    assert await client.start()
    assert client.set_visible(False)
    assert not client.show()
    assert not client.move(500, 500)
    assert not client.click(500, 500)
    assert client.set_visible(True)
    assert client.move(500, 500)
    await until(lambda: any(e.get("cmd") == "move" for e in client.events))
    assert [e["cmd"] for e in client.events if e.get("evt") == "cmd"] == ["hide", "show", "move"]
    await client.stop()


async def test_desktop_status_reaches_the_panel_with_cursor_hidden(client: OverlayClient) -> None:
    assert await client.start()
    client.set_visible(False)
    client.set_status(telegram="connected", agent="running", task="नोटपैड खोलो")
    await until(lambda: any(e.get("cmd") == "status" for e in client.events))
    status = next(e for e in client.events if e.get("cmd") == "status")
    assert status["agent"] == "running"
    assert status["telegram"] == "connected" and status["task"] == "नोटपैड खोलो"
    await client.stop()


async def test_stop_is_idempotent_and_sends_nothing_afterwards(
    client: OverlayClient,
) -> None:
    assert await client.start()
    await client.stop()
    await client.stop()  # idempotent
    assert client.send("show") is False  # no live overlay after stop


async def test_overlay_crash_restarts_then_degrades_without_raising() -> None:
    dying = [sys.executable, "-c", "print('{\"evt\":\"ready\"}')"]
    client = OverlayClient(argv=dying, ready_timeout=2.0,
                           max_restarts=1, restart_delay=0.05)
    assert await client.start()  # first life came up fine
    await until(lambda: not client.enabled, timeout=5.0)  # crashed → degraded
    assert client._restarts == 1  # exactly max_restarts respawns (03 §4)
    assert client.send("move", x=1, y=1) is False  # agent keeps working


async def test_overlay_that_never_starts_fails_softly() -> None:
    client = OverlayClient(argv=[sys.executable, "-c", "import sys; sys.exit(3)"],
                           ready_timeout=0.3)
    assert await client.start() is False
    assert client.send("show") is False  # soft failure, never raises


async def test_overlay_can_request_app_shutdown_with_svg_hidden() -> None:
    requested = asyncio.Event()
    client = OverlayClient(
        argv=FAKE, visible=False, status_bar=True, on_stop_requested=requested.set,
    )
    assert await client.start()
    try:
        assert client.send("status", agent="test_stop_request")
        await asyncio.wait_for(requested.wait(), timeout=3)
    finally:
        await client.stop()


async def test_spawn_error_disables_the_client() -> None:
    client = OverlayClient(argv=["definitely-not-a-real-overlay.exe"],
                           ready_timeout=0.3)
    assert await client.start() is False
    assert client.enabled is False
    assert client.send("show") is False
