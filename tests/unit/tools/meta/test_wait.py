"""T1.4 — meta.wait: capped sleep between steps."""

from __future__ import annotations

import time

import pytest
from pydantic import ValidationError

from fultos.tools.base import ToolContext
from fultos.tools.meta import wait as wait_mod


async def test_wait_sleeps_about_requested_time() -> None:
    started = time.perf_counter()
    result = await wait_mod.TOOL.run(
        wait_mod.WaitParams(seconds=0.2), ToolContext(task_id="t-1")
    )
    elapsed = time.perf_counter() - started
    assert result.ok
    assert result.data == {"waited_s": 0.2, "capped": False}
    assert elapsed >= 0.15  # actually waited (not a no-op)


async def test_wait_caps_at_300_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(wait_mod.asyncio, "sleep", fake_sleep)
    result = await wait_mod.TOOL.run(
        wait_mod.WaitParams(seconds=9999), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert result.data == {"waited_s": wait_mod.MAX_WAIT_S, "capped": True}
    assert slept == [wait_mod.MAX_WAIT_S]  # capped value is what actually sleeps


def test_wait_rejects_non_positive() -> None:
    with pytest.raises(ValidationError):
        wait_mod.WaitParams(seconds=0)
