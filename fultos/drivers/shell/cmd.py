"""drivers/shell/cmd.py — cmd.exe runner for batch-style commands (03 §6).

Same contract as `powershell.py`: non-interactive, hard timeout that kills the
process tree, UTF-8 code page forced (`chcp 65001`), truncated output, never
raises on a non-zero exit. Used when a command is plain CMD syntax.
"""

from __future__ import annotations

import asyncio

from fultos.core.logger import get_logger
from fultos.drivers.shell.powershell import (  # shared result + helpers
    DEFAULT_TIMEOUT,
    MAX_OUTPUT,
    ShellResult,
    _truncate,
)

log = get_logger("shell")

CMD_EXE = "cmd.exe"
# /D = skip AutoRun, /Q = no echo, /A = ASCII out — we set the code page ourselves
BASE_ARGS = ["/D", "/Q", "/C"]
UTF8_CHCP = "chcp 65001 >nul & "


async def run(
    command: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cwd: str | None = None,
    max_output: int = MAX_OUTPUT,
) -> ShellResult:
    """Run a CMD command with a hard timeout; UTF-8 first so Unicode survives (15 §2)."""
    cmd = [CMD_EXE, *BASE_ARGS, UTF8_CHCP + command]
    return await _execute(cmd, command, timeout=timeout, cwd=cwd, max_output=max_output)


async def _execute(
    cmd: list[str], display: str, *, timeout: float, cwd: str | None, max_output: int
) -> ShellResult:
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
    except FileNotFoundError as exc:
        return ShellResult(display, 127, "", f"cmd not found: {exc}")
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        await _kill_tree(proc)
        log.warning(f"cmd timeout after {timeout}s: {display[:80]!r}")
        return ShellResult(display, -1, "", f"timed out after {timeout}s", timed_out=True)
    stdout = _truncate(out_b.decode("utf-8", errors="replace"), max_output)
    stderr = _truncate(err_b.decode("utf-8", errors="replace"), max_output)
    log.info(f"cmd exit={proc.returncode}: {display[:80]!r}")
    return ShellResult(display, proc.returncode or 0, stdout, stderr)


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill child + descendants (taskkill /T) so timeouts leave nothing behind."""
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill", "/F", "/T", "/PID", str(proc.pid),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(killer.communicate(), timeout=5)
    except (FileNotFoundError, TimeoutError):
        pass
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
