"""T1.5 — brain/loop_guard: budgets, repetition, no-progress, cancel/pause (06 §7)."""

from __future__ import annotations

from pathlib import Path

from fultos.brain.loop_guard import LoopGuard


def test_step_limit_stops() -> None:
    guard = LoopGuard(max_steps=3)
    assert guard.check(0) is None
    assert guard.check(2) is None
    assert guard.check(3) == "step limit"
    assert guard.check(4) == "step limit"          # sticky: keeps returning the reason
    assert guard.stop_detail == "max_steps=3"


def test_time_limit_uses_injected_clock() -> None:
    now = [0.0]
    guard = LoopGuard(max_task_seconds=10, clock=lambda: now[0])
    assert guard.check(0) is None
    now[0] = 9.9
    assert guard.check(1) is None
    now[0] = 10.0
    assert guard.check(2) == "time limit"


def test_token_limit() -> None:
    guard = LoopGuard(max_tokens=1000)
    assert guard.check(0, tokens=999) is None
    assert guard.check(1, tokens=1000) == "token limit"


def test_identical_call_repetition_limit() -> None:
    guard = LoopGuard(max_repeat=3)
    for _ in range(2):
        guard.note_call("mouse.click", {"x": 1, "y": 2})
        assert guard.check(0) is None  # 2 repeats still fine
    guard.note_call("mouse.click", {"x": 1, "y": 2})
    assert guard.check(1) == "repeated call"
    # different args are a different key — each stays under the limit:
    other = LoopGuard(max_repeat=3)
    for _ in range(2):
        other.note_call("mouse.click", {"x": 9, "y": 9})
        other.note_call("mouse.click", {"x": 1, "y": 1})
    assert other.check(0) is None


def test_no_progress_identical_screenshot_three_times(tmp_path: Path) -> None:
    shot = tmp_path / "shot.png"
    guard = LoopGuard(max_same_screenshot=3)
    for _ in range(2):
        shot.write_bytes(b"same-bytes")
        guard.note_screenshot(str(shot))
        assert guard.check(0) is None
    shot.write_bytes(b"same-bytes")
    guard.note_screenshot(str(shot))
    assert guard.check(1) == "no progress"
    # a changed screen resets nothing but adds a fresh key — still allowed:
    shot.write_bytes(b"different")
    fresh = LoopGuard(max_same_screenshot=3)
    fresh.note_screenshot(str(shot))
    fresh.note_screenshot(str(shot))
    assert fresh.check(0) is None


def test_missing_screenshot_file_is_ignored(tmp_path: Path) -> None:
    guard = LoopGuard()
    guard.note_screenshot(str(tmp_path / "gone.png"))  # no crash, no stop
    assert guard.check(0) is None


def test_failures_counter_resets_on_success() -> None:
    guard = LoopGuard()
    guard.note_result(False)
    guard.note_result(False)
    assert guard.failures == 2  # router switches to reasoning at >= 2 (06 §4)
    guard.note_result(True)
    assert guard.failures == 0


def test_cancel_and_pause_flags() -> None:
    guard = LoopGuard()
    assert guard.cancelled is False and guard.paused is False
    guard.cancel()
    assert guard.check(0) == "cancelled" and guard.cancelled
    assert guard.stop_detail == "cancelled by owner"
    paused = LoopGuard()
    paused.pause("owner pressed pause")
    assert paused.check(0) == "paused" and paused.paused
    assert paused.stop_detail == "owner pressed pause"
    # first stop wins:
    guard2 = LoopGuard()
    guard2.cancel()
    guard2.pause()
    assert guard2.check(0) == "cancelled"
