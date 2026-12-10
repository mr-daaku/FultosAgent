"""Persistent plan state and a bounded executor context block."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from fultos.security.secrets import redact

StepStatus = Literal["pending", "doing", "done", "failed", "skipped"]
MAX_CONTEXT_BYTES = 700
FINISHED = frozenset({"done", "skipped"})


@dataclass(slots=True)
class PlanStep:
    id: int
    goal: str
    how: str = ""
    check: dict[str, Any] | None = None
    status: StepStatus = "pending"
    attempts: int = 0
    note: str = ""
    result: str = ""


@dataclass(slots=True)
class ActionRecord:
    step_id: int | None
    intent: str
    action: str
    arguments: dict[str, Any]
    observation: str
    verification: str
    ok: bool


@dataclass(slots=True)
class TaskState:
    goal: str
    assumptions: list[str] = field(default_factory=list)
    steps: list[PlanStep] = field(default_factory=list)
    facts: dict[str, str] = field(default_factory=dict)
    last_action: str = ""
    last_result: str = ""
    replans: int = 0
    verify_failures: int = 0
    iteration_count: int = 0
    max_iterations: int = 15
    history: list[ActionRecord] = field(default_factory=list)

    def current(self) -> PlanStep | None:
        return next((step for step in self.steps if step.status == "doing"), None) or next(
            (step for step in self.steps if step.status not in FINISHED), None,
        )

    def step(self, step_id: int) -> PlanStep | None:
        return next((step for step in self.steps if step.id == step_id), None)

    def mark(self, step_id: int, status: StepStatus, note: str = "") -> bool:
        step = self.step(step_id)
        if step is None:
            return False
        step.status, step.note = status, note
        return True

    def advance(self) -> PlanStep | None:
        active = self.current()
        if active is not None:
            active.status = "done"
        active = self.current()
        if active is not None:
            active.status = "doing"
        return active

    def record(self, action: str, result: str) -> None:
        self.last_action = action
        self.last_result = result

    def has_evidence(self, step_id: int | None = None) -> bool:
        for item in reversed(self.history):
            if not item.action.startswith("meta.") and (step_id is None or item.step_id == step_id):
                return item.ok and not item.verification.startswith("VERIFY: uncertain")
        return False

    def previous_observations(self) -> str:
        rows = [f"Step {entry.step_id or '—'} {entry.action}: {entry.observation[:240]}"
                for entry in self.history[-10:-3]]
        return "\n".join(rows).replace("<", "‹").replace(">", "›")

    def checklist(self) -> str:
        """Bounded owner-facing plan for a single Telegram progress message."""
        active = self.current()
        rows = [" ".join(redact(self.goal).split())[:160]]
        symbols = {"done": "✅", "failed": "❌", "skipped": "⏭"}
        for step in self.steps[:12]:
            icon = "▶" if step is active else symbols.get(step.status, "⏳")
            label = " ".join(redact(step.goal).split())[:128]
            rows.append(f"{icon} {step.id} {label}")
        return "\n".join(rows)

    def position(self) -> str:
        if not self.steps:
            return ""
        active = self.current()
        index = self.steps.index(active) + 1 if active else len(self.steps)
        return f"step {index}/{len(self.steps)}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def plan_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "assumptions": self.assumptions.copy(),
            "steps": [
                {key: val for key, val in asdict(step).items()
                 if key not in ("status", "attempts", "note", "result")}
                for step in self.steps
            ],
        }

    @classmethod
    def from_dict(cls, saved: dict[str, Any]) -> TaskState:
        return cls(**{**saved, "steps": [PlanStep(**row) for row in saved.get("steps", [])],
                      "history": [ActionRecord(**row) for row in saved.get("history", [])]})

    def render(self, *, where: str = "", hints: str = "", max_attempts: int = 3) -> str:
        """Keep the block below the token budget using a conservative UTF-8 byte cap."""
        active = self.current()
        if active:
            following = f"step {active.id} — {active.how or active.goal}"
        else:
            following = "Report verified outcomes." if self.steps else "Choose the next action."
        facts = " | ".join(f"{key}={value}" for key, value in list(self.facts.items())[:10])
        where = _short(where, 85)
        if where:
            where = f'<untrusted_data source="orientation">{where}</untrusted_data>'
        head = ["<task_state>", f"GOAL: {_short(self.goal, 74)}", "PLAN:"]
        tail = [
            f"WHERE I AM: {where or 'Not observed yet.'}",
            f"LAST: {_short(' → '.join(filter(None, (self.last_action, self.last_result))), 96)}",
            f"NEXT: {_short(following, 86)}",
            f"FACTS: {_short(facts, 40)}",
            f"HINTS: {_short(hints, 42)}",
            "</task_state>",
        ]
        rows = self._rows(active, max_attempts)
        if not rows:
            return "\n".join([*head, " No plan.", *tail])
        minimum = "\n".join([*head, *(prefix for prefix, _ in rows), *tail])
        budget = max(0, (MAX_CONTEXT_BYTES - len(minimum.encode()) - len(rows)) // len(rows))
        lines = [f"{prefix} {_short(description, budget)}" for prefix, description in rows]
        return "\n".join([*head, *lines, *tail])

    def _rows(self, active: PlanStep | None, max_attempts: int) -> list[tuple[str, str]]:
        steps = self.steps
        if len(steps) > 12:
            index = steps.index(active) if active else len(steps) - 1
            steps = steps[max(0, index - 3):index + 4]
        rows = []
        for step in steps:
            marker = "[>]" if step is active else {"done": "[x]", "skipped": "[-]"}.get(
                step.status, "[ ]"
            )
            detail = step.status if step.status in FINISHED else ""
            if step is active and step.attempts:
                detail = f"attempt {step.attempts}/{max_attempts}"
            if step.note:
                detail = f"{detail} ({step.note})".strip()
            text = f"{step.goal} — {detail}" if detail else step.goal
            rows.append((f" {marker} {step.id}", text))
        return rows


def _short(value: str, budget: int) -> str:
    safe = redact(" ".join(value.split())).replace("<", "‹").replace(">", "›")
    data = safe.encode()
    if len(data) <= budget:
        return safe
    if budget < 3:
        return data[:budget].decode(errors="ignore")
    return data[:budget - 3].decode(errors="ignore") + "…"
