"""T0.5 — lifecycle: single-instance mutex, DPI awareness, shutdown hooks (03 §4)."""

from __future__ import annotations

import signal

from fultos.core import lifecycle


def test_dpi_awareness_never_raises() -> None:
    assert lifecycle.set_dpi_awareness() in (True, False)
    assert lifecycle.set_dpi_awareness() in (True, False)  # idempotent


def test_single_instance_mutex_detects_conflict() -> None:
    name = "Local\\FultosAgentTestMutex"
    assert lifecycle.acquire_single_instance(name) is True  # first caller owns it
    saved_handle = lifecycle._mutex_handle
    lifecycle._mutex_handle = None  # simulate "another process already holds it"
    try:
        assert lifecycle.acquire_single_instance(name) is False
    finally:
        lifecycle._mutex_handle = saved_handle
        lifecycle.release_single_instance()
    assert lifecycle._mutex_handle is None


def test_default_mutex_name_matches_spec() -> None:
    assert lifecycle.MUTEX_NAME == "Global\\FultosAgent"  # 03 §4


def test_shutdown_hooks_run_reversed_and_isolate_errors() -> None:
    order: list[str] = []
    lifecycle.add_shutdown_hook(lambda: order.append("first-registered"))
    lifecycle.add_shutdown_hook(lambda: order.append("second-registered"))

    def broken() -> None:
        raise RuntimeError("hook boom")

    lifecycle.add_shutdown_hook(broken)
    lifecycle.shutdown()  # must not raise; runs reversed
    assert order == ["second-registered", "first-registered"]
    assert lifecycle._shutdown_hooks == []  # cleared after run


def test_install_signal_handlers_restores_after_test() -> None:
    sigs = (signal.SIGINT, signal.SIGTERM)
    previous = {s: signal.getsignal(s) for s in sigs}
    try:
        lifecycle.install_signal_handlers()
        assert signal.getsignal(signal.SIGINT) is not previous[signal.SIGINT]
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old)
