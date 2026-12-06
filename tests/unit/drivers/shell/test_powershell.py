"""T1.3 — drivers/shell/powershell: non-interactive runner, timeout, UTF-8 (15 §2)."""

from __future__ import annotations

from fultos.drivers.shell import powershell


async def test_powershell_runs_simple_expression() -> None:
    result = await powershell.run("1 + 1")
    assert result.ok and result.exit_code == 0
    assert result.stdout.strip() == "2"
    assert result.as_dict()["command"] == "1 + 1"


async def test_powershell_nonzero_exit_is_captured_not_raised() -> None:
    result = await powershell.run("Write-Error 'bad'; exit 3")
    assert not result.ok and result.exit_code == 3
    assert "bad" in result.stderr


async def test_powershell_timeout_kills_and_reports() -> None:
    result = await powershell.run("Start-Sleep -Seconds 30", timeout=1.0)
    assert result.timed_out and result.exit_code == -1
    assert "timed out" in result.stderr


async def test_powershell_output_is_truncated() -> None:
    result = await powershell.run("'x' * 50000", max_output=1000)
    assert len(result.stdout) < 5000
    assert "[truncated" in result.stdout


async def test_powershell_utf8_unicode_survives() -> None:
    result = await powershell.run("[Console]::Write('héllo — ✓')")
    assert "héllo — ✓" in result.stdout  # UTF-8 prefix kills mojibake (15 §2)


async def test_powershell_prompt_hangs_impossible() -> None:
    # -NonInteractive: a Read-Host fails fast instead of hanging forever (15 §2)
    result = await powershell.run("Read-Host 'enter'", timeout=10.0)
    assert not result.ok  # error, NOT a hang


async def test_shell_result_shape() -> None:
    result = await powershell.run("'a','b' -join ','")
    data = result.as_dict()
    assert set(data) == {"command", "exit_code", "stdout", "stderr", "timed_out"}
    assert data["stdout"].strip() == "a,b"
