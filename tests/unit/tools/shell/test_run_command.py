"""T1.4 — shell.run_command: both shells, failures as data, timeout (03 §6, 15 §2)."""

from __future__ import annotations

from fultos.tools.base import ToolContext
from fultos.tools.shell import run_command


def test_tool_contract() -> None:
    assert run_command.TOOL.name == "shell.run_command"
    assert int(run_command.TOOL.risk) == 2  # MEDIUM base; args raise it (11 §5)


async def test_run_powershell_success() -> None:
    ctx = ToolContext(task_id="t-1")
    result = await run_command.TOOL.run(
        run_command.RunCommandParams(command="1 + 1"), ctx
    )
    assert result.ok, result.error
    assert result.data["exit_code"] == 0 and result.data["success"] is True
    assert result.data["stdout"].strip() == "2"
    assert result.data["shell"] == "powershell"


async def test_run_cmd_success() -> None:
    result = await run_command.TOOL.run(
        run_command.RunCommandParams(command="echo hi", shell="cmd"), ToolContext(task_id="t-1")
    )
    assert result.ok and "hi" in result.data["stdout"]
    assert result.data["shell"] == "cmd"


async def test_failure_carries_exit_code_and_stderr() -> None:
    result = await run_command.TOOL.run(
        run_command.RunCommandParams(command="Write-Error boom; exit 4"), ToolContext(task_id="t-1")
    )
    assert not result.ok
    assert result.data["exit_code"] == 4 and result.data["success"] is False
    assert "exit 4" in (result.error or "")
    assert "boom" in result.data["stderr"]  # LLM still sees the output


async def test_timeout_is_reported_not_raised() -> None:
    result = await run_command.TOOL.run(
        run_command.RunCommandParams(command="Start-Sleep -Seconds 30", timeout_s=1),
        ToolContext(task_id="t-1"),
    )
    assert not result.ok and result.data["timed_out"] is True
    assert "timed out" in (result.error or "")


async def test_command_is_still_logged_for_audit() -> None:
    class FakeLog:
        def __init__(self) -> None:
            self.lines: list[str] = []

        def info(self, msg: str) -> None:
            self.lines.append(msg)

        def error(self, msg: str) -> None:
            self.lines.append(msg)

    fake = FakeLog()
    await run_command.TOOL.run(
        run_command.RunCommandParams(command="dir"), ToolContext(log=fake, task_id="t-1")
    )
    assert fake.lines and "run_command" in fake.lines[0] and "dir" in fake.lines[0]
