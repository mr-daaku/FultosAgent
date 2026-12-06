"""T1.3 — drivers/screen/monitors: geometry, clamping, DPI scale (03 §6, 15 §2)."""

from __future__ import annotations

from fultos.drivers.screen import monitors


def test_list_monitors_returns_at_least_primary() -> None:
    found = monitors.list_monitors()
    assert found and found[0].index == 1
    for m in found:
        assert m.width > 0 and m.height > 0
        assert m.right == m.left + m.width and m.bottom == m.top + m.height


def test_virtual_bounds_contain_primary_monitor() -> None:
    left, top, width, height = monitors.virtual_bounds()
    primary = monitors.list_monitors()[0]
    assert width >= primary.width and height >= primary.height
    assert primary.contains(*primary.center)


def test_monitor_at_finds_the_display_under_a_point() -> None:
    primary = monitors.list_monitors()[0]
    hit = monitors.monitor_at(*primary.center)
    assert hit is not None and hit.index == primary.index
    far = (primary.left + primary.width + 100_000, primary.top + 100_000)
    assert monitors.monitor_at(*far) is None


def test_is_on_screen_and_clamp_pull_points_inside() -> None:
    primary = monitors.list_monitors()[0]
    assert monitors.is_on_screen(*primary.center) is True
    assert monitors.is_on_screen(primary.left + 500_000, primary.top) is False
    clamped = monitors.clamp(primary.left + 500_000, primary.top + 500_000)
    assert monitors.is_on_screen(*clamped)  # off-screen click → nearest edge (15 §2)


def test_dpi_scale_is_positive_float() -> None:
    primary = monitors.list_monitors()[0]
    scale = monitors.dpi_scale(*primary.center)
    assert isinstance(scale, float) and scale > 0
