"""T0.7 — main.py flags, --check output/exit code, FultosApp start/stop (09 T0.7)."""

from __future__ import annotations

from pathlib import Path

import main as main_module
from fultos.core import lifecycle
from fultos.core.app import Check, FultosApp

ROOT = Path(__file__).resolve().parents[2]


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
    assert "[SKIP] overlay" in out  # not built until T1.8 (DECISIONS.md)
    assert "telegram" in out and "[SKIP] telegram" not in out  # built at T1.6


def test_check_line_format() -> None:
    assert Check("db", "fail", "boom").line() == "[FAIL] db — boom"
    assert Check("db", "ok", "fine").line() == "[OK  ] db — fine"


async def test_app_start_and_stop(tmp_path: Path) -> None:
    app = FultosApp(db_path=tmp_path / "app.db")
    assert await app.start() is True
    assert app.settings is not None
    assert app.db is not None and app.registry is not None and app.bus is not None
    await app.stop()
    core_log = (ROOT / "logs" / "core.log").read_text(encoding="utf-8")
    assert "FultosAgent started" in core_log
    assert "FultosAgent stopped" in core_log


async def test_app_refuses_second_instance(tmp_path: Path) -> None:
    assert lifecycle.acquire_single_instance() is True  # we hold Global\FultosAgent
    saved = lifecycle._mutex_handle
    lifecycle._mutex_handle = None  # simulate another process already holding it
    try:
        app = FultosApp(db_path=tmp_path / "second.db")
        assert await app.start() is False
        assert app.db is None
    finally:
        lifecycle._mutex_handle = saved
        lifecycle.release_single_instance()
