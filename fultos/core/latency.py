"""Per-task monotonic timings without command text or tool arguments."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter_ns

NS_PER_MS = 1_000_000
_STAGES = ("route", "compile", "plan_llm", "observe", "llm", "lock", "tool", "verify", "app_load")
_ACTIONS = {
    "screen.screenshot", "windows.open_app", "windows.open_settings", "windows.notepad_write",
    "windows.focus_window", "windows.minimize", "windows.maximize", "windows.close_window",
    "windows.close_app", "windows.ui_click", "system.volume",
    "windows.press_control", "windows.calculate",
    "desktop.click", "desktop.set_value", "desktop.act",
}


@dataclass(frozen=True)
class TimedSpan:
    stage: str
    start: int
    end: int
    label: str = ""


@dataclass
class Latency:
    origin: int = field(default_factory=perf_counter_ns)
    stt_end: int | None = None
    backend: str = ""
    marks: dict[str, int] = field(default_factory=dict)
    spans: list[TimedSpan] = field(default_factory=list)

    def mark(self, name: str, at: int | None = None) -> None:
        self.marks.setdefault(name, at if at is not None else perf_counter_ns())

    def offset(self, at: int | None) -> float | None:
        return None if at is None else round(max(0, at - self.origin) / NS_PER_MS, 2)

    def add(self, stage: str, start: int, end: int, label: str = "") -> None:
        if end >= start:
            self.spans.append(TimedSpan(stage, start, end, label))

    def occupied(self, stage: str, before: int | None = None) -> float:
        """Elapsed union so parallel tool spans do not double-count wall time."""
        intervals = sorted((s.start, min(s.end, before) if before is not None else s.end)
                           for s in self.spans if s.stage == stage)
        end, total = self.origin, 0
        for left, right in intervals:
            if right > max(end, left):
                total += right - max(end, left)
                end = right
        return round(total / NS_PER_MS, 2)

    def summary(self) -> dict[str, float | int | str | None]:
        first, end = self.marks.get("first_action"), self.marks.get("done")
        first_ms, total = self.offset(first), self.offset(end)
        speech = self.offset(self.stt_end)
        ack = self.offset(self.marks.get("ack"))
        return {
            "stt_ms": speech,
            "stt_backend": self.backend,
            "ack_ms": ack,
            "ack_after_input_ms": (round(max(0, ack - (speech or 0)), 2)
                                   if ack is not None else None),
            "queue_ms": self.offset(self.marks.get("start")),
            **{f"{stage}_ms": self.occupied(stage) for stage in _STAGES},
            "first_action_ms": first_ms,
            "action_after_input_ms": (
                round(max(0, first_ms - (speech or 0)), 2) if first_ms is not None else None
            ),
            "first_verified_ms": self.offset(self.marks.get("first_verified")),
            "total_ms": total,
            "overhead_ms": round(max(0, total - self.occupied("app_load", end)), 2)
            if total is not None else None,
            "llm_calls": sum(span.stage == "llm" for span in self.spans),
        }


current: ContextVar[Latency | None] = ContextVar("task_latency", default=None)


def mark(name: str) -> None:
    if trace := current.get():
        trace.mark(name)


def is_action(tool: str) -> bool:
    return tool.startswith(("mouse.", "keyboard.", "browser.")) or tool in _ACTIONS


@contextmanager
def measure(stage: str, label: str = "") -> Iterator[None]:
    trace = current.get()
    started = perf_counter_ns()
    try:
        yield
    finally:
        if trace is not None:
            trace.add(stage, started, perf_counter_ns(), label)


def compact(values: dict[str, object]) -> str:
    items = ("stt", "ack", "queue", "route", "compile", "plan_llm", "observe", "llm",
             "lock", "tool", "verify",
             "app_load", "first_action", "overhead", "total")
    return " · ".join(f"{stage} {value:.0f}ms" for stage in items
                      if isinstance(value := values.get(f"{stage}_ms"), (int, float)))
