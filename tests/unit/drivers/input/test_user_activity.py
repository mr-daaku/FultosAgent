"""T1.7 — drivers/input/user_activity.py: idle detection + cursor save/restore."""

from __future__ import annotations

import pytest

from fultos.drivers.input import user_activity as ua


@pytest.fixture(autouse=True)
def clean_saved() -> None:
    ua._saved = None
    yield
    ua._saved = None


def test_idle_seconds_and_owner_active_shape() -> None:
    idle = ua.idle_seconds()
    assert isinstance(idle, float) and idle >= 0
    assert isinstance(ua.owner_active(), bool)


def test_wait_until_idle_returns_bool_quickly() -> None:
    # either the owner is idle already, or we time out — never hangs the task
    assert isinstance(ua.wait_until_idle(timeout=0.05), bool)


def test_cursor_save_and_restore_roundtrip() -> None:
    before = ua.cursor_pos()
    assert isinstance(before[0], int) and isinstance(before[1], int)
    ua.save_cursor()
    assert ua.restore_cursor() is True
    assert ua.cursor_pos() == before  # cursor ends where the owner left it


def test_restore_without_save_is_a_noop() -> None:
    assert ua.restore_cursor() is False  # nothing saved yet
    ua.save_cursor()
    ua.save_cursor()  # second save must not overwrite the owner's position
    assert ua.restore_cursor() is True
    assert ua.restore_cursor() is False  # consumed


def test_threshold_constant_is_sane() -> None:
    assert ua.IDLE_THRESHOLD_S > 0 and ua.WAIT_TIMEOUT_S > 0
