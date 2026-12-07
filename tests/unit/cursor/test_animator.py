"""T1.8 — cursor/animator.py: easing, glide timing, bezier, badges (02 §2)."""

from __future__ import annotations

from fultos.cursor import animator


def test_ease_is_smooth_and_bounded() -> None:
    assert animator.ease(0.0) == 0.0 and animator.ease(1.0) == 1.0
    assert abs(animator.ease(0.5) - 0.5) < 1e-9  # symmetric ease-in-out
    prev = -1.0
    for i in range(21):
        value = animator.ease(i / 20)
        assert value >= prev - 1e-9  # monotonic
        prev = value
    assert animator.ease(-3) == 0.0 and animator.ease(9) == 1.0  # clamped


def test_all_speeds_glide_and_longer_moves_get_more_time() -> None:
    assert animator.move_duration_ms(2500, "fast") == animator.FAST_MS
    assert animator.move_duration_ms(0, "fast") >= 150
    for speed in ("normal", "human"):
        near = animator.move_duration_ms(10, speed)
        far = animator.move_duration_ms(5000, speed)
        assert animator.MIN_MS <= near <= far <= animator.MAX_MS
        assert far > near


def test_frames_is_at_least_one() -> None:
    assert animator.frames(0) == 1 and animator.frames(400) == 24


def test_human_path_starts_ends_on_target_and_bows_off_the_line() -> None:
    path = animator.human_path(0, 0, 100, 0, steps=10)
    assert path[0] == (0, 0) and path[-1] == (100, 0)
    mid = path[len(path) // 2]
    assert abs(mid[1]) > 1  # curved: off the straight line (02 §2)


def test_ripple_expands_and_fades() -> None:
    r0, a0 = animator.ripple(0.0)
    r1, a1 = animator.ripple(1.0)
    assert (r0, a0) == (0.0, 1.0) and (r1, a1) == (1.0, 0.0)
    assert animator.ripple(99)[0] == 1.0  # clamped


def test_idle_is_half_opacity_then_fades_after_five_seconds() -> None:
    assert animator.idle_opacity(0.0) == 0.5
    assert animator.idle_opacity(5.0) == 0.5  # hold for 5 s (02 §2)
    assert 0.0 < animator.idle_opacity(5.5) < 0.5  # fading
    assert animator.idle_opacity(7.0) == 0.0  # gone


def test_typing_blinks_thinking_pulses_error_flashes() -> None:
    assert animator.caret_on(0.0) and not animator.caret_on(0.3)  # 2 Hz blink
    glows = [animator.glow_alpha(t / 10) for t in range(100)]
    assert min(glows) >= 0.35 and max(glows) <= 0.85  # subtle pulse (02 §2)
    assert animator.error_flash(0.0) == 1.0
    assert animator.error_flash(0.25) == 0.5  # decays over 0.5 s
    assert animator.error_flash(3.0) == 0.0
