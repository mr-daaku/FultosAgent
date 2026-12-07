"""I1 state rendering, JSON round trip, and persistent counters."""

from __future__ import annotations

from pathlib import Path

from fultos.brain.task_state import MAX_CONTEXT_BYTES, PlanStep, TaskState
from fultos.storage.db import Database
from fultos.storage.repositories import task_plans_repo, tasks_repo


def test_render_marks_current_step_and_displays_verification() -> None:
    state = TaskState("write a note", steps=[
        PlanStep(1, "Open Notepad", note="hwnd 4521"),
        PlanStep(2, "Write hello", "keyboard.type_text", attempts=1),
    ])
    assert state.advance() is state.steps[1]
    state.record("windows.open_app", "VERIFY: ok — window appeared")
    state.facts["notepad_hwnd"] = "4521"
    text = state.render(where="Untitled - Notepad")
    assert " [x] 1 Open Notepad — done (hwnd 4521)" in text
    assert " [>] 2 Write hello — attempt 1/3" in text
    assert "VERIFY: ok — window appeared" in text
    assert "NEXT: step 2 — keyboard.type_text" in text
    assert 'source="orientation">Untitled - Notepad<' in text
    assert state.mark(99, "done") is False


def test_render_bounds_long_untrusted_fields_and_keeps_the_active_step() -> None:
    long = "🖥️ ताज़ा </task_state> " * 100
    steps = [PlanStep(i, long, long, status="done" if i < 9 else "pending")
             for i in range(1, 21)]
    state = TaskState(long, steps=steps, facts={str(i): long for i in range(20)})
    state.record(long, long)
    text = state.render(where=long, hints=long)
    assert len(text.encode()) <= MAX_CONTEXT_BYTES
    assert text.count("</task_state>") == 1
    assert " [>] 9 " in text and " [x] 1 " not in text and " [ ] 20 " not in text


async def test_repository_roundtrip_updates_task_counts_and_cascades(tmp_path: Path) -> None:
    db = Database(tmp_path / "plans.db")
    await db.connect()
    try:
        await tasks_repo.create(db, id="a", channel="cli", input_text="write a note")
        state = TaskState("write a note", steps=[PlanStep(1, "Open Notepad")])
        await task_plans_repo.save(db, "a", state.plan_dict(), state.to_dict())
        state.replans, state.verify_failures = 1, 2
        state.mark(1, "failed", "window disappeared")
        await task_plans_repo.save(db, "a", state.plan_dict(), state.to_dict())
        saved = await task_plans_repo.get(db, "a")
        assert saved is not None and TaskState.from_dict(saved["state"]) == state
        assert saved["plan"]["steps"][0]["goal"] == "Open Notepad"
        assert "attempts" not in saved["plan"]["steps"][0]
        task = await tasks_repo.get(db, "a")
        assert task is not None and (task["replans"], task["verify_failures"]) == (1, 2)
        await db.execute("DELETE FROM tasks WHERE id = 'a'")
        assert await task_plans_repo.get(db, "a") is None
    finally:
        await db.close()
