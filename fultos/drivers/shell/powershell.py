"""drivers/shell/powershell.py — non-interactive PowerShell runner (03 §6, 15 §2).

- `-NoProfile -NonInteractive -ExecutionPolicy Bypass` → no prompts/hangs (15 §2).
- UTF-8 forced (`[Console]::OutputEncoding` + `$OutputEncoding`) → no mojibake (15 §2).
- Hard timeout kills the whole process tree; output truncated to `max_output`.
Exit code + stdout/stderr are returned; never raises on a non-zero exit.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from fultos.core.logger import get_logger

log = get_logger("shell")

DEFAULT_TIMEOUT = 60.0          # 03 §4: tools have timeouts; shell is the longest
MAX_OUTPUT = 20_000            # chars returned to the brain (context stays small)
UTF8_PREFIX = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "$OutputEncoding=[Text.Encoding]::UTF8; "
)
PS_EXE = "powershell.exe"
BASE_ARGS = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]


@dataclass(frozen=True)
class ShellResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def as_dict(self) -> dict[str, object]:
        return {
            "command": self.command,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timed_out": self.timed_out,
        }


def _truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [truncated {len(text) - limit} chars]"


async def run(
    script: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cwd: str | None = None,
    max_output: int = MAX_OUTPUT,
) -> ShellResult:
    """Run a PowerShell script non-interactively with a hard timeout (15 §2)."""
    # UTF-8 prefix first (15 §2: no mojibake), then the caller's script verbatim
    cmd = [PS_EXE, *BASE_ARGS, "-Command", UTF8_PREFIX + script]
    return await _execute(cmd, script, timeout=timeout, cwd=cwd, max_output=max_output)


async def run_file(
    path: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cwd: str | None = None,
) -> ShellResult:
    """Execute a .ps1 file (args appended by caller)."""
    cmd = [PS_EXE, *BASE_ARGS, "-File", path]
    return await _execute(cmd, path, timeout=timeout, cwd=cwd, max_output=MAX_OUTPUT)


async def _execute(
    cmd: list[str], display: str, *, timeout: float, cwd: str | None, max_output: int
) -> ShellResult:
    started = asyncio.get_event_loop().time()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            # force UTF-8 child console so Unicode isn't mojibake (15 §2)
        )
    except FileNotFoundError as exc:
        return ShellResult(display, 127, "", f"powershell not found: {exc}")
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        await _kill_tree(proc)
        log.warning(f"powershell timeout after {timeout}s: {display[:80]!r}")
        return ShellResult(display, -1, "", f"timed out after {timeout}s", timed_out=True)
    elapsed = asyncio.get_event_loop().time() - started
    stdout = _truncate(out_b.decode("utf-8", errors="replace"), max_output)
    stderr = _truncate(err_b.decode("utf-8", errors="replace"), max_output)
    log.info(
        f"powershell exit={proc.returncode} in {elapsed:.1f}s: {display[:80]!r}"
    )
    return ShellResult(display, proc.returncode or 0, stdout, stderr)


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill the child AND its descendants (taskkill /T) so nothing keeps running."""
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill", "/F", "/T", "/PID", str(proc.pid),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(killer.communicate(), timeout=5)
    except (FileNotFoundError, TimeoutError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
