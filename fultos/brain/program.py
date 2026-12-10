"""Typed command program, dependency validation and tool allowlist."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from fultos.brain.verification_checks import Check

COMPILED_TOOLS = frozenset({
    "windows.open_app", "windows.notepad_write", "windows.open_settings",
    "browser.open_url", "browser.web_search", "browser.play_youtube",
    "browser.youtube_control", "browser.scroll_page", "screen.screenshot", "system.volume",
})
SINGLE_INPUT_TOOLS = COMPILED_TOOLS | {
    "windows.minimize", "windows.close_app", "windows.press_control", "windows.calculate",
    "windows.close_window", "windows.save_note",
}


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,20}$")
    do: str = Field(min_length=1, max_length=64)
    args: dict[str, Any]
    after: list[str] = Field(default_factory=list, max_length=8)
    expect: dict[str, Any] = Field(default_factory=lambda: {"type": "native"})
    risk: Literal["SAFE", "LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"

    def check(self) -> Check | None:
        if self.expect == {"type": "native"}:
            return None
        check = Check.for_plan(self.expect)
        if check.type in {"llm_judge", "screen_changed", "clipboard_contains"}:
            raise ValueError("Use a specific objective check.")
        return check


class Program(BaseModel):
    model_config = ConfigDict(extra="forbid")
    say: str = Field(default="", max_length=300)
    steps: list[Step] = Field(default_factory=list, max_length=8)
    confidence: float = Field(ge=0, le=1)
    missing: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_graph(self) -> Program:
        ids = {step.id for step in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError("Each step needs a unique id.")
        if any(set(step.after) - ids for step in self.steps):
            raise ValueError("Every dependency must name a step in the program.")
        self.order()
        return self

    def order(self) -> list[Step]:
        ordered: list[Step] = []
        remaining = list(self.steps)
        seen: set[str] = set()
        while remaining:
            step = next((step for step in remaining if set(step.after) <= seen), None)
            if step is None:
                raise ValueError("Program dependencies contain a cycle.")
            ordered.append(step)
            seen.add(step.id)
            remaining.remove(step)
        return ordered

    def validate_tools(self, registry: Any, hidden: set[str], *, compiled: bool = True) -> None:
        allowed = COMPILED_TOOLS if compiled else SINGLE_INPUT_TOOLS
        for step in self.steps:
            tool = registry.get(step.do)
            if step.do not in allowed or step.do in hidden or tool is None:
                raise ValueError("A required action is unavailable.")
            if set(step.args) - set(tool.Params.model_fields):
                raise ValueError("A tool argument has no matching parameter.")
            tool.Params.model_validate(step.args)
            step.check()
