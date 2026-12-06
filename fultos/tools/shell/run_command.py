"""shell.run_command — run one command via the shell drivers (03 §6, 15 §2).

Risk: base MEDIUM; `risk_classifier` (11 §5) raises it — allowlisted read-only
commands stay MEDIUM (auto in normal mode), anything unknown = HIGH → confirm,
blocked patterns (format, reg delete, …) → deny at the gate.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from fultos.drivers.shell import cmd, powershell
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

MAX_TIMEOUT_S = 120


class RunCommandParams(BaseModel):
    command: str = Field(..., min_length=1, max_length=8_000, description="Command to run")
    shell: str = Field("powershell", pattern="^(powershell|cmd)$", description="Which shell")
    timeout_s: int = Field(60, ge=1, le=MAX_TIMEOUT_S, description="Hard timeout (15 §2)")


class RunCommand(Tool[RunCommandParams]):
    name = "shell.run_command"
    description = (
        "Run a shell command (PowerShell by default) and return exit_code, stdout, "
        "stderr. Non-interactive, hard timeout, output truncated. Prefer read-only "
        "commands; risky ones need owner confirmation."
    )
    risk = Risk.MEDIUM
    Params = RunCommandParams
    timeout_s = MAX_TIMEOUT_S + 10  # driver timeout governs; registry must not cut earlier

    async def run(self, args: RunCommandParams, ctx: ToolContext) -> ToolResult:
        runner = powershell.run if args.shell == "powershell" else cmd.run
        try:
            result = await runner(args.command, timeout=float(args.timeout_s))
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            if ctx.log:
                ctx.log.error(f"run_command crashed: {type(exc).__name__}: {exc}")
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        data: dict[str, Any] = result.as_dict()
        data["shell"] = args.shell
        data["success"] = result.ok
        if ctx.log:
            ctx.log.info(
                f"run_command [{args.shell}] exit={result.exit_code} "
                f"timed_out={result.timed_out}: {args.command[:80]!r}"
            )
        if not result.ok:
            error = (
                f"timed out after {args.timeout_s}s"
                if result.timed_out
                else f"exit {result.exit_code}: {(result.stderr or result.stdout)[:500]}"
            )
            return ToolResult(ok=False, data=data, error=error)
        return ToolResult(ok=True, data=data)


TOOL = RunCommand()
