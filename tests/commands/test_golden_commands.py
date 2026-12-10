"""Replay expected command programs and recorded structured compiler replies."""

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import yaml

from fultos.brain import compiler, fast_path, skills
from fultos.brain.program import Program
from fultos.core import feedback
from fultos.drivers.windows import known_folders, win_api
from fultos.integrations.openai_compat import ChatReply, ToolCall
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo
from fultos.tools.base import Risk, ToolContext
from fultos.tools.registry import ToolRegistry
from fultos.tools.windows import save_note
from scripts.feedback_to_test import to_case

CASES = yaml.safe_load(Path(__file__).with_name("golden_commands.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def registry() -> ToolRegistry:
    registry = ToolRegistry()
    assert registry.discover() == []
    return registry


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
async def test_golden_command(case: dict[str, Any], registry: ToolRegistry,
                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(win_api, "foreground_window", lambda: 12345)
    program = skills.match(case["text"])
    if response := case.get("response"):
        assert program is None
        llm = AsyncMock()
        llm.chat.return_value = ChatReply(tool_calls=[ToolCall("call", "run_program", response)])
        program = await compiler.compile_goal(case["text"], llm, registry.schemas(), 1)
        llm.chat.assert_awaited_once()
        if program and not fast_path._grounded(case["text"], program):
            program = Program(confidence=0, missing=["Clarify the target."])
    if case["expect"] == "ask":
        assert program and (program.confidence < .7 or program.missing)
        return
    assert program and program.confidence >= .7 and not program.missing
    program.validate_tools(registry, set(), compiled=bool(case.get("response")))
    expanded = {"$documents": str(known_folders.documents()),
                "$downloads": str(known_folders.downloads()),
                "$notes": str(known_folders.documents() / "notes.txt")}
    expected = [{name: {key: expanded.get(value, value) if isinstance(value, str) else value
                        for key, value in args.items()}}
                for step in case["expect"] for name, args in step.items()]
    assert [{step.do: step.args} for step in program.order()] == expected
    if case.get("independent"):
        assert not any(step.after for step in program.steps)
    if case.get("chained"):
        assert program.steps[1].after == [program.steps[0].id]
    if case.get("approval"):
        assert registry.get(program.steps[0].do).risk >= Risk.HIGH


async def test_save_note_preserves_an_existing_file(tmp_path: Path) -> None:
    params = save_note.SaveNoteParams(path=str(tmp_path / "note.txt"), text="first\nline")
    assert (await save_note.TOOL.run(params, ToolContext())).ok
    again = await save_note.TOOL.run(params.model_copy(update={"text": "replacement"}),
                                    ToolContext())
    assert not again.ok and again.data["clarify"]
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "first\nline"


async def test_feedback_writes_only_the_selected_telegram_task(tmp_path: Path) -> None:
    identifier = str(uuid4())
    db = Database(tmp_path / "feedback.db")
    await db.connect()
    try:
        await tasks_repo.create(db, id=identifier, channel="telegram", input_text="notepad kholo")
        destination = tmp_path / "feedback"
        assert "saved" in await feedback.save(db, identifier, "open Calculator", destination)
        import json

        result = json.loads((destination / f"{identifier}.json").read_text(encoding="utf-8"))
        assert to_case(result, "review-1", "ask")["text"] == "notepad kholo"
        assert "already" in await feedback.save(db, identifier, directory=destination)
    finally:
        await db.close()
