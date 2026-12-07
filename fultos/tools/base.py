"""tools/base.py — the tool contract every feature file follows (03 §8).

One class per file, tool name = `<folder>.<file stem>` (e.g. `mouse.click`),
file ends with `TOOL = <Instance>()`. Tools never raise out of `run()` — they
return `ToolResult(ok=False, error=...)` so the LLM can recover (03 §10).
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel

#: Each tool narrows this to its own Params model: `class Click(Tool[ClickParams])`.
#: Keeps `run(args: …)` typed and mypy-LSP-clean (10 §2 template + generics).
P = TypeVar("P", bound=BaseModel)


class Risk(IntEnum):
    """Risk levels — policy table in 11_AUTH_AND_SECURITY §3."""

    SAFE = 0      # read-only, no side effects
    LOW = 1       # harmless side effects
    MEDIUM = 2    # changes UI/app state, reversible
    HIGH = 3      # hard to undo / wide effect → confirm
    CRITICAL = 4  # system-level / irreversible → always confirm


class ToolResult(BaseModel):
    """Uniform tool return value — errors are data, not exceptions (03 §10)."""

    ok: bool
    data: Any = None
    error: str | None = None
    screenshot_path: str | None = None


@dataclass
class ToolContext:
    """What a tool may touch, handed in by the registry at execute-time.

    `bus` is duck-typed (tools must not import core — dependency direction, 03 §3);
    event publishing helpers are wired in T1.2+.
    """

    log: Any = None                 # pre-bound logger (category + tool + task)
    task_id: str | None = None
    settings: Any = None            # core.config.Settings
    db: Any = None                  # storage.db.Database
    drivers: Any = None             # drivers facade
    cursor: Any = None              # cursor.overlay_client
    bus: Any = None                 # core.event_bus.EventBus (duck-typed)
    actor: str = "agent"
    extra: dict[str, Any] = field(default_factory=dict)


def input_mode(ctx: ToolContext) -> str:
    """`input.mode` from settings — "auto" when unset/headless (03 §6)."""
    return str(getattr(getattr(ctx.settings, "input", None), "mode", "auto"))


def pause_for_owner(ctx: ToolContext) -> bool:
    """Wait for the owner to stop using the PC before real input (03 §6)."""
    value = getattr(getattr(ctx.settings, "input", None), "pause_when_user_active",
                    True)
    return bool(value)


def show_intent(ctx: ToolContext, x: int | None = None,
                y: int | None = None) -> None:
    """Surface the overlay cursor before acting — every tool does this (02 §2).

    A missing overlay (disabled/failed) must never fail the tool itself.
    """
    if ctx.cursor is None:
        return
    try:
        ctx.cursor.show()
        if x is not None and y is not None:
            ctx.cursor.move(int(x), int(y))
    except Exception:  # noqa: BLE001 — visual only; the action still runs
        pass


async def point_before_click(
    ctx: ToolContext, x: int, y: int, label: str | None = None
) -> None:
    """Give the overlay time to reach the target before sending input."""
    cursor = ctx.cursor
    if cursor is None or not getattr(cursor, "visible", True):
        return
    try:
        if label:
            cursor.label(label)
        cursor.show()
        travel_ms = getattr(cursor, "travel_ms", None)
        duration = travel_ms(x, y) if callable(travel_ms) else 320
        if cursor.move(x, y, ms=duration):
            await asyncio.sleep((duration + 34) / 1000)
    except Exception:  # noqa: BLE001 — overlay failures do not block the input
        pass


def click_feedback(ctx: ToolContext, x: int, y: int, button: str = "left") -> None:
    if ctx.cursor is not None:
        try:
            ctx.cursor.click(x, y, button)
        except Exception:  # noqa: BLE001 — visual feedback only
            pass


class Tool(ABC, Generic[P]):
    """Base class — see 10_FEATURE_DEVELOPMENT §2 for the full template."""

    name: ClassVar[str]              # "mouse.click" (category.feature)
    description: ClassVar[str]        # shown to the LLM
    risk: ClassVar[Risk]
    Params: ClassVar[type[BaseModel]]
    timeout_s: ClassVar[float] = 30

    @abstractmethod
    async def run(self, args: P, ctx: ToolContext) -> ToolResult:
        """Do the thing. MUST catch its own exceptions and return ToolResult."""
        raise NotImplementedError

    def params_schema(self) -> dict[str, Any]:
        """OpenAI-style JSON schema of `Params` (used by registry.schemas(), T1.1)."""
        return self.Params.model_json_schema()
