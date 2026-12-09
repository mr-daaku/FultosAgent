"""brain/loop_guard.py — budgets, stuck-loop and cancel/pause detection (06 §7).

Limits: max_steps=15, max_task_seconds=600, max_tokens=200k, identical-call
repetition 3, no-progress detector (same screenshot hash 3×). `check()` returns
a stop reason (None = keep going); `cancel()`/`pause()` set flags the loop reads
every step. Hitting a limit → loop stops, reports, asks the owner to continue.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_MAX_STEPS = 15
DEFAULT_MAX_SECONDS = 600.0
DEFAULT_MAX_TOKENS = 200_000
DEFAULT_MAX_REPEAT = 3
DEFAULT_MAX_SAME_SHOTS = 3


class LoopGuard:
    """Per-task budget enforcer. The loop calls `check()` before every step."""

    def __init__(
        self,
        *,
        max_steps: int = DEFAULT_MAX_STEPS,
        max_task_seconds: float = DEFAULT_MAX_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        max_repeat: int = DEFAULT_MAX_REPEAT,
        max_same_screenshot: int = DEFAULT_MAX_SAME_SHOTS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_steps = max_steps
        self.max_task_seconds = max_task_seconds
        self.max_tokens = max_tokens
        self.max_repeat = max_repeat
        self.max_same_screenshot = max_same_screenshot
        self._clock = clock
        self._started = clock()
        self.failures = 0  # consecutive tool failures (router: >= 2 → reasoning)
        self._calls: Counter[str] = Counter()
        self._shots: Counter[str] = Counter()
        self._screen_key: tuple[str, int | None] | None = None
        self.same_screen_steps = 0
        self.repeated_calls = 0
        self._stop: tuple[str, str] | None = None  # (reason, detail)
        self._resume = asyncio.Event()
        self._resume.set()

    # --- the loop's per-step gate ------------------------------------------

    def check(self, step: int, *, tokens: int = 0) -> str | None:
        """Stop reason, or None to continue. Call once per step, before the LLM."""
        if self._stop is not None:
            return self._stop[0]
        if step >= self.max_steps:
            return self._set("step limit", f"max_steps={self.max_steps}")
        if self._clock() - self._started >= self.max_task_seconds:
            return self._set("time limit", f"max_task_seconds={self.max_task_seconds:g}s")
        if tokens >= self.max_tokens:
            return self._set("token limit", f"max_tokens={self.max_tokens}")
        return None

    def _set(self, reason: str, detail: str) -> str:
        if self._stop is None:
            self._stop = (reason, detail)
        return self._stop[0]

    @property
    def stop_reason(self) -> str | None:
        return self._stop[0] if self._stop else None

    @property
    def stop_detail(self) -> str:
        return self._stop[1] if self._stop else ""

    # --- observations -------------------------------------------------------

    def note_call(self, name: str, args: dict[str, Any], *, stop_on_repeat: bool = True) -> None:
        """Track identical (name, args) calls; 3 repeats = stuck loop (06 §7)."""
        key = f"{name}:{json.dumps(args, sort_keys=True, default=str)}"
        self._calls[key] += 1
        self.repeated_calls = self._calls[key]
        if stop_on_repeat and self.repeated_calls >= self.max_repeat:
            self._set("repeated call", f"{name} ran {self._calls[key]}x with same args")

    def note_screenshot(self, path: str) -> None:
        """Hash a saved screenshot; same hash 3× = no visual progress (06 §7)."""
        try:
            digest = hashlib.sha1(Path(path).read_bytes()).hexdigest()[:16]
        except OSError:
            return
        self._shots[digest] += 1
        if self._shots[digest] >= self.max_same_screenshot:
            self._set("no progress", f"identical screenshot {self._shots[digest]}x")

    def note_result(self, ok: bool) -> None:
        """Consecutive tool failures: 06 §4 recovery routing uses failures >= 2."""
        self.failures = 0 if ok else self.failures + 1

    def note_screen_hash(self, digest: str | None, step_id: int | None) -> None:
        """Track consecutive observations of the same plan step and screen."""
        key = (digest, step_id) if digest is not None else None
        self.same_screen_steps = (
            self.same_screen_steps + 1 if key and key == self._screen_key else int(key is not None)
        )
        self._screen_key = key

    def reset_progress(self) -> None:
        """Start tracking patterns again after an approach or plan step changes."""
        self._calls.clear()
        self.repeated_calls = 0
        self.same_screen_steps = 0
        self._screen_key = None

    # --- owner controls -----------------------------------------------------

    def cancel(self, detail: str = "cancelled by owner") -> None:
        self._set("cancelled", detail)
        self._resume.set()

    def suspend(self, paused: bool) -> None:
        if paused:
            self._resume.clear()
        else:
            self._resume.set()

    async def wait_resumed(self) -> None:
        await self._resume.wait()

    def pause(self, detail: str = "paused by owner") -> None:
        self._set("paused", detail)

    @property
    def cancelled(self) -> bool:
        return self._stop is not None and self._stop[0] == "cancelled"

    @property
    def paused(self) -> bool:
        return self._stop is not None and self._stop[0] == "paused"
