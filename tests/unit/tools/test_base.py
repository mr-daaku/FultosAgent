"""T0.6 — tool contract: Risk, ToolResult, ToolContext, Tool ABC (03 §8)."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


def test_risk_levels_match_security_table() -> None:
    assert [r.name for r in Risk] == ["SAFE", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    assert [int(r) for r in Risk] == [0, 1, 2, 3, 4]


def test_tool_result_defaults_and_errors_as_data() -> None:
    ok = ToolResult(ok=True, data={"x": 1})
    assert ok.error is None and ok.screenshot_path is None
    failed = ToolResult(ok=False, error="window not found")
    assert failed.ok is False and failed.data is None


def test_tool_context_defaults() -> None:
    ctx = ToolContext()
    assert ctx.task_id is None and ctx.actor == "agent"
    assert ctx.drivers is None and ctx.cursor is None and ctx.db is None
    ctx.extra["dry_run"] = True
    assert ctx.extra == {"dry_run": True}


def test_tool_is_abstract_and_schema_helper() -> None:
    with pytest.raises(TypeError):
        Tool()  # type: ignore[abstract]

    class DummyParams(BaseModel):
        x: int

    class Dummy(Tool):
        name = "meta.dummy"
        description = "dummy"
        risk = Risk.SAFE
        Params = DummyParams

        async def run(self, args: BaseModel, ctx: ToolContext) -> ToolResult:
            return ToolResult(ok=True)

    schema = Dummy().params_schema()
    assert schema["properties"]["x"]["type"] == "integer"
    assert Dummy().timeout_s == 30  # default timeout from contract
