"""T1.4 — meta.done: stop signal with summary (06 §2)."""

from __future__ import annotations

from fultos.tools.base import ToolContext
from fultos.tools.meta import done as done_mod


class FakeLog:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, msg: str) -> None:
        self.lines.append(msg)


async def test_done_marks_task_finished_and_logs() -> None:
    fake = FakeLog()
    ctx = ToolContext(log=fake, task_id="t-1")
    result = await done_mod.TOOL.run(
        done_mod.DoneParams(summary="Opened notepad and typed hello."), ctx
    )
    assert result.ok
    assert result.data == {
        "finished": True,
        "success": True,
        "summary": "Opened notepad and typed hello.",
    }
    assert fake.lines and "all" not in fake.lines[0]  # real line written
    assert "Opened notepad" in fake.lines[0]


async def test_done_can_report_failure() -> None:
    ctx = ToolContext(task_id="t-1")
    result = await done_mod.TOOL.run(
        done_mod.DoneParams(summary="Could not find the button.", success=False), ctx
    )
    assert result.ok and result.data["finished"] is True and result.data["success"] is False


async def test_done_rejects_blank_summary() -> None:
    ctx = ToolContext(task_id="t-1")
    result = await done_mod.TOOL.run(done_mod.DoneParams(summary="   "), ctx)
    assert not result.ok and "empty" in (result.error or "")
