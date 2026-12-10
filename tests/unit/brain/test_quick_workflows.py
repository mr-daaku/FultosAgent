from unittest.mock import AsyncMock

import pytest

from fultos.brain import quick_workflows
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.orientation import Observation
from fultos.brain.task_state import TaskState
from fultos.brain.verification_checks import Evidence, Verdict
from fultos.tools.base import ToolContext, ToolResult


@pytest.mark.parametrize(("second", "tool", "params"), [
    ("notepad open karke usme hello likho.", "windows.notepad_write", {"text": "hello"}),
    ("settings Open karke app ke list me jao", "windows.open_settings", {"page": "installed_apps"}),
])
def test_reported_requests_are_two_known_actions(second: str, tool: str, params: dict) -> None:
    actions = quick_workflows.match("Youtube par song chao aur " + second)
    assert [(call.name, call.arguments) for call, _ in actions] == [
        ("browser.play_youtube", {"query": "song"}), (tool, params),
    ]


def test_unrecognized_clause_leaves_the_whole_request_for_the_planner() -> None:
    assert not quick_workflows.match("Youtube par song chao aur volume ko bees par set karo")


async def test_a_failed_video_does_not_skip_the_independent_notepad_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def checked(env: Evidence, mode: str, state: TaskState, call, index: int):
        assert mode == "normal"
        assert state.current().id == index
        if index == 1:
            return ToolResult(ok=False, error="Video unavailable"), Verdict("failed", "No video")
        return ToolResult(ok=True), Verdict("ok", "Verified")

    monkeypatch.setattr(quick_workflows.loop_steps, "checked_call", checked)
    monkeypatch.setattr(quick_workflows.loop_steps, "save_state", AsyncMock())
    env = Evidence(ToolContext(), None, None, Observation())
    text = "Youtube par song chao aur notepad open karke usme hello likho"
    state = TaskState(text)
    actions = quick_workflows.match(text)
    outcome = await quick_workflows.run(env, "normal", state, LoopGuard(), actions)
    assert outcome.status == "failed" and outcome.steps == 2
    assert [step.status for step in state.steps] == ["failed", "done"]
    assert "Video unavailable" in outcome.summary and "Notepad" in outcome.summary
