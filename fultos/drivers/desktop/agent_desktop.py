"""Discover and run the optional accessibility CLI without a command shell."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fultos.core.logger import get_logger
from fultos.core.settings_types import DesktopCfg
from fultos.drivers.desktop.envelope import Envelope, failure, parse

log = get_logger("desktop")
security_log = get_logger("security")
_fingerprints: set[Path] = set()


@dataclass(frozen=True)
class Probe:
    status: Literal["ok", "skip", "warn"]
    detail: str


def discover(config: DesktopCfg) -> Path | None:
    if config.binary:
        candidate = Path(config.binary).expanduser()
        return candidate.resolve() if candidate.is_file() else None
    if found := shutil.which("agent-desktop"):
        return Path(found).resolve()
    if appdata := os.environ.get("APPDATA"):
        candidate = Path(appdata) / "npm" / "agent-desktop.cmd"
        if candidate.is_file():
            return candidate.resolve()
    return None


def _invocation(binary: Path) -> tuple[str, ...]:
    suffix = binary.suffix.casefold()
    if suffix == ".py":
        return sys.executable, str(binary)
    if suffix == ".cmd":
        # Resolve the npm entry point. Shell scripts cannot safely carry arbitrary argv.
        package = binary.parent / "node_modules" / "agent-desktop"
        metadata = json.loads((package / "package.json").read_text(encoding="utf-8"))
        bins = metadata.get("bin", {})
        relative = bins if isinstance(bins, str) else bins.get("agent-desktop", "")
        script = (package / relative).resolve()
        node = shutil.which("node")
        if not node or not script.is_relative_to(package.resolve()) or not script.is_file():
            raise OSError("npm agent-desktop entry point unavailable")
        return str(Path(node).resolve()), str(script)
    if suffix in {".bat", ".ps1"}:
        raise OSError("Use the native agent-desktop executable or npm entry point")
    return (str(binary),)


class AgentDesktop:
    def __init__(self, config: DesktopCfg, *, bench_passed: bool = False) -> None:
        self.config = config
        self.bench_passed = bench_passed
        self.ready = False
        self.version = ""
        self._command: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        selected = self.config.backend == "agent_desktop" or self.bench_passed
        return self.ready and selected and all(Path(path).is_file() for path in self._command)

    async def probe(self) -> Probe:
        self.ready = False
        self._command = ()
        if self.config.backend == "native":
            return Probe("skip", "native backend selected")
        try:
            binary = discover(self.config)
            if binary is None:
                return Probe("skip", "agent-desktop not installed")
            self._command = _invocation(binary)
        except (OSError, TypeError, ValueError, AttributeError) as exc:
            log.warning(f"agent-desktop discovery failed: {type(exc).__name__}")
            return Probe("warn", "agent-desktop entry point unavailable")
        version = await self.run(("version",))
        status = await self.run(("status",)) if version.ok else version
        status_data = status.data if isinstance(status.data, dict) else {}
        privacy = status_data.get("state_root_privacy") or {}
        accessibility = (status_data.get("permissions") or {}).get("accessibility") or {}
        if (not status.ok or status_data.get("ready") is False or privacy.get("ok") is False
                or accessibility.get("state") not in {None, "granted"}):
            privacy_error = privacy.get("error", {})
            error = (status.error.code if status.error
                     else privacy_error.get("code", "UIA_UNAVAILABLE"))
            return Probe("warn", f"agent-desktop blocked or unavailable ({error})")
        data = version.data
        reported = data.get("version", version.version) if isinstance(data, dict) else data
        self.version = str(reported or version.version)
        self.ready = True
        await asyncio.to_thread(_fingerprint, Path(self._command[-1]))
        pin = self.config.version_pin
        if pin and self.version.removeprefix("v") != pin.removeprefix("v"):
            return Probe("warn", f"version {self.version} differs from pin {pin}")
        mode = "enabled" if self.available else "waiting for benchmark, native selected"
        return Probe("ok", f"version {self.version}, UI Automation ready, {mode}")

    async def run(
        self, argv: tuple[str, ...], stdin: str | None = None, timeout: float | None = None,
    ) -> Envelope:
        command = argv[0] if argv else ""
        if not command or command.casefold() == "cursor-overlay":
            return failure(command, "POLICY_DENIED", "Keep the Fultos SVG overlay.")
        if not self._command:
            return failure(command, "UNAVAILABLE", "agent-desktop is unavailable.")
        try:
            proc = await asyncio.create_subprocess_exec(
                *self._command, *argv,
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except (OSError, ValueError) as exc:
            log.warning(f"agent-desktop {command} spawn failed: {type(exc).__name__}")
            return failure(command, "SPAWN_ERROR", "Could not run agent-desktop.")
        try:
            limit = min(timeout or self.config.timeout_s, self.config.timeout_s)
            async with asyncio.timeout(limit):
                payload = stdin.encode("utf-8") if stdin is not None else None
                out, _ = await proc.communicate(payload)
        except TimeoutError:
            await _stop(proc)
            return failure(command, "TIMEOUT", "agent-desktop command timed out.")
        except asyncio.CancelledError:
            await _stop(proc)
            raise
        except (OSError, UnicodeError):
            await _stop(proc)
            return failure(command, "IO_ERROR", "Could not read agent-desktop output.")
        result = parse(out, command, proc.returncode or 0)
        log.debug(f"agent-desktop {command} ok={result.ok}, exit={proc.returncode}")
        return result


async def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    try:
        await proc.communicate()
    except OSError:
        await proc.wait()


def _fingerprint(binary: Path) -> None:
    if binary in _fingerprints:
        return
    try:
        with binary.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        fingerprint = bytes.fromhex(digest).hex(":")
        security_log.info(f"agent-desktop entry point {binary.name} SHA-256 {fingerprint}")
        _fingerprints.add(binary)
    except OSError as exc:
        security_log.warning(f"could not fingerprint agent-desktop: {type(exc).__name__}")
