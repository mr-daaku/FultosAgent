"""cursor/animator.py — easing, glide timing, bezier, ripple (02 §2).

Pure math, no Qt: the overlay process, the client and the unit tests share one
source of truth for how the cursor behaves. Per 02 §2: `fast` = near-instant,
`normal`/`human` glide 150–400 ms depending on distance with ease-in-out,
`human` follows a curved Bezier path; idle sits at 50 % opacity and fades
after 5 s; typing blinks, thinking pulses, error flashes red.
"""

from __future__ import annotations

import math

MIN_MS, MAX_MS = 260, 660
FAST_MS = 180
FPS = 60
RIPPLE_MS = 450            # clicking ring lifetime (02 §2)


def ease(t: float) -> float:
    """Ease-in-out cubic: slow start, slow end. t and result in 0..1."""
    t = min(max(t, 0.0), 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def move_duration_ms(distance: float, speed: str = "fast") -> int:
    """Glide time for `distance` physical px at `speed` (fast|normal|human)."""
    if speed == "fast":
        return FAST_MS
    frac = min(max(distance, 0.0), 3000.0) / 3000.0
    return int(round(MIN_MS + frac * (MAX_MS - MIN_MS)))


def frames(duration_ms: int, fps: int = FPS) -> int:
    """Animation steps for a glide of `duration_ms` (always ≥ 1)."""
    return max(1, int(round(duration_ms / 1000.0 * fps)))


def human_path(x0: float, y0: float, x1: float, y1: float, *,
               bow: float = 0.25, steps: int = 24) -> list[tuple[float, float]]:
    """Quadratic Bezier from (x0,y0) to (x1,y1) bowing off the straight line."""
    steps = max(2, steps)
    return [curve_point(x0, y0, x1, y1, index / steps, bow) for index in range(steps + 1)]


def curve_point(
    x0: float, y0: float, x1: float, y1: float, t: float, bow: float = 0.25
) -> tuple[float, float]:
    cx = (x0 + x1) / 2 - (y1 - y0) * bow
    cy = (y0 + y1) / 2 + (x1 - x0) * bow
    u = 1 - t
    return (u * u * x0 + 2 * u * t * cx + t * t * x1,
            u * u * y0 + 2 * u * t * cy + t * t * y1)


def ripple(progress: float) -> tuple[float, float]:
    """Clicking ring → (radius factor 0..1, alpha 1..0) as it expands."""
    p = min(max(progress, 0.0), 1.0)
    return p, 1.0 - p


def idle_opacity(elapsed_s: float, *, hold_s: float = 5.0,
                 fade_s: float = 1.0) -> float:
    """Idle = 50 % opacity, fades to 0 over `fade_s` after `hold_s` (02 §2)."""
    if elapsed_s <= hold_s:
        return 0.5
    return max(0.0, 0.5 * (1.0 - (elapsed_s - hold_s) / fade_s))


def caret_on(elapsed_s: float, hz: float = 2.0) -> bool:
    """Typing badge blinks at `hz` (02 §2)."""
    return (elapsed_s * hz) % 1.0 < 0.5


def glow_alpha(elapsed_s: float) -> float:
    """Thinking: subtle pulsing glow between 0.35 and 0.85 (02 §2)."""
    return 0.6 + 0.25 * math.sin(elapsed_s * 2 * math.pi * 0.8)


def error_flash(elapsed_s: float, duration_s: float = 0.5) -> float:
    """Error: red flash decaying to 0 over `duration_s` (02 §2)."""
    if elapsed_s < 0:
        return 0.0
    return max(0.0, 1.0 - elapsed_s / duration_s)
