"""T1.3 — drivers/shell/cmd: CMD runner, exit codes, timeout, truncation (15 §2)."""

from __future__ import annotations

from fultos.drivers.shell import cmd


async def test_cmd_echo_and_exit_code() -> None:
    result = await cmd.run("echo hello")
    assert result.ok and "hello" in result.stdout
    fail = await cmd.run("exit 7")
    assert fail.exit_code == 7 and not fail.ok


async def test_cmd_timeout_kills() -> None:
    result = await cmd.run("ping -n 30 127.0.0.1 >nul", timeout=1.0)
    assert result.timed_out and "timed out" in result.stderr


async def test_cmd_truncates_output() -> None:
    result = await cmd.run("for /L %i in (1,1,10000) do @echo xxxxxxxxxxxx", max_output=500)
    assert len(result.stdout) < 1000 and "[truncated" in result.stdout


async def test_cmd_unicode_survives_via_chcp() -> None:
    result = await cmd.run("echo héllo — ✓")
    assert "héllo" in result.stdout  # chcp 65001 first (15 §2)
