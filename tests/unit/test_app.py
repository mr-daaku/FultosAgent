"""T0.7 — main.py flags, --check output/exit code, FultosApp start/stop (09 T0.7)."""

from __future__ import annotations

import asyncio
import os
from functools import partial
from pathlib import Path

import pytest

import main as main_module
from fultos.core import lifecycle
from fultos.core.app import Check, FultosApp

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def app_mutex(monkeypatch: pytest.MonkeyPatch) -> str:
    name = f"Local\\FultosAgent-unit-app-{os.getpid()}"
    acquire = partial(lifecycle.acquire_single_instance, name)
    monkeypatch.setattr("fultos.core.app.acquire_single_instance", acquire)
    return name


def test_parser_flags() -> None:
    args = main_module.build_parser().parse_args(["--check", "--debug"])
    assert args.check is True and args.debug is True
    plain = main_module.build_parser().parse_args([])
    assert plain.check is False and plain.debug is False


def test_main_check_flag_exits_zero(capsys) -> None:
    rc = main_module.main(["--check"])
    assert rc == 0, "clean Phase 0 tree must pass --check"
    out = capsys.readouterr().out
    assert "CHECK OK" in out
    for item in ("settings", "permissions", "models.json", "env", "db", "tools"):
        assert item in out
    assert "[OK  ] overlay" in out  # T1.8 built it — real check, not a skip
    assert "telegram" in out and "[SKIP] telegram" not in out  # built at T1.6


def test_check_line_format() -> None:
    assert Check("db", "fail", "boom").line() == "[FAIL] db — boom"
    assert Check("db", "ok", "fine").line() == "[OK  ] db — fine"


async def test_app_start_and_stop(tmp_path: Path, monkeypatch, app_mutex: str) -> None:
    started: list[bool] = []
    status: dict[str, str] = {}

    class FakeOverlay:  # never spawn Qt in unit tests (03 §4 contract kept)
        def __init__(self, cfg=None, *, visible=None, status_bar=False,
                     on_stop_requested=None) -> None:
            self.cfg = cfg
            self.visible = visible
            self.on_stop_requested = on_stop_requested
            assert status_bar

        def set_status(self, **values: str) -> None:
            status.update(values)

        async def start(self) -> bool:
            started.append(True)
            return True

        async def stop(self) -> None:
            started.append(False)

    monkeypatch.setattr("fultos.core.app.OverlayClient", FakeOverlay)
    monkeypatch.setattr("fultos.core.voice_runtime.mic_pc.devices", list)
    monkeypatch.setattr("fultos.channels.voice.tts.speech.available", lambda: False)
    measured = asyncio.Event()

    async def measure(*_args: object) -> tuple[str, int]:
        measured.set()
        return "Good", 300

    monkeypatch.setattr("fultos.core.connection_quality.measure", measure)
    app = FultosApp(db_path=tmp_path / "app.db")
    assert await app.start() is True
    assert app.settings is not None
    assert app.db is not None and app.registry is not None and app.bus is not None
    assert app.overlay is not None and started == [True]  # overlay wired (T1.9)
    await asyncio.wait_for(measured.wait(), 2)
    await app.bus.emit("channel.status", channel="telegram", state="connected")
    await app.bus.emit("task.started", task_id="active", title="Open Notepad")
    await app.bus.emit("task.finished", task_id="queued", status="cancelled")
    assert status.pop("voice")["devices"] == []
    link = status.pop("link")
    assert not link["enabled"] and link["port"] == 8766
    assert (link["key"], link["address"], link["device"]) == ("", "", "")
    assert not link["viewing"] and not link["ticket"]
    assert status == {
        "agent": "running", "task": "Open Notepad", "telegram": "connected", "mic": "no mic",
        "level": 0, "step": "", "network": {"quality": "Good", "latency_ms": 300},
    }
    await app.bus.emit("task.finished", task_id="active", status="done")
    assert status["agent"] == "ready" and status["task"] == ""
    app.overlay.on_stop_requested()
    await asyncio.wait_for(app.wait_for_stop(), timeout=1)
    await app.stop()
    assert app.overlay is None and started[-1] is False  # overlay stopped too
    core_log = (ROOT / "logs" / "core.log").read_text(encoding="utf-8")
    assert "FultosAgent started" in core_log
    assert "FultosAgent stopped" in core_log


async def test_app_refuses_second_instance(tmp_path: Path, app_mutex: str) -> None:
    assert lifecycle.acquire_single_instance(app_mutex) is True
    saved = lifecycle._mutex_handle
    lifecycle._mutex_handle = None  # simulate another process already holding it
    try:
        app = FultosApp(db_path=tmp_path / "second.db")
        assert await app.start() is False
        assert app.db is None
    finally:
        lifecycle._mutex_handle = saved
        lifecycle.release_single_instance()


@pytest.mark.parametrize("during_start", [True, False])
async def test_pill_stop_interrupts_startup(
    monkeypatch: pytest.MonkeyPatch, during_start: bool,
) -> None:
    app = FultosApp()
    starting = asyncio.Event()
    cancelled = asyncio.Event()
    cleaned = asyncio.Event()
    monkeypatch.setattr("fultos.core.app.signal.signal", lambda *_: None)

    async def start() -> bool:
        if during_start:
            app.request_stop()
        return True

    async def channels() -> None:
        starting.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    async def stop() -> None:
        cleaned.set()

    monkeypatch.setattr(app, "start", start)
    monkeypatch.setattr(app, "_start_channels", channels)
    monkeypatch.setattr(app, "stop", stop)
    run = asyncio.create_task(app.run())
    if not during_start:
        await asyncio.wait_for(starting.wait(), timeout=1)
        app.request_stop()
    assert await asyncio.wait_for(run, timeout=1) == 0
    assert cleaned.is_set()
    assert cancelled.is_set() == (not during_start)
