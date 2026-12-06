"""drivers/windows/processes.py — process list/kill via psutil (03 §6).

Used by `tools/system/*` (T1.4) and the shell drivers' timeout kill path.
`kill_process` is elevated-risk: it lands in the audit log through the gate
(11 §4) — this module only does the mechanical work.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psutil

from fultos.core.logger import get_logger

log = get_logger("process")


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    cpu_percent: float
    memory_mb: float
    status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "name": self.name,
            "cpu_percent": self.cpu_percent,
            "memory_mb": self.memory_mb,
            "status": self.status,
        }


def list_processes(catch_errors: bool = True) -> list[ProcessInfo]:
    """All visible processes, biggest memory first. Permissions failures skipped."""
    out: list[ProcessInfo] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info", "status"]):
        try:
            info = proc.info
            rss = info["memory_info"].rss if info["memory_info"] else 0
            out.append(
                ProcessInfo(
                    pid=int(info["pid"]),
                    name=str(info["name"] or ""),
                    cpu_percent=0.0,  # filled on demand: first call returns 0 anyway
                    memory_mb=round(rss / 1e6, 1),
                    status=str(info["status"] or ""),
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            if not catch_errors:
                raise
    out.sort(key=lambda p: p.memory_mb, reverse=True)
    return out


def find_process(name: str | None = None, pid: int | None = None) -> list[ProcessInfo]:
    """Processes matching a (case-insensitive) name substring and/or pid."""
    wanted = list_processes()
    if pid is not None:
        return [p for p in wanted if p.pid == pid]
    if name:
        needle = name.lower()
        return [p for p in wanted if needle in p.name.lower()]
    return wanted


def kill_process(
    pid: int | None = None, name: str | None = None, *, force: bool = True
) -> list[int]:
    """Terminate matching processes; returns pids actually killed.

    Raises psutil.NoSuchProcess when nothing matched (caller surfaces a clear
    tool error). `force=True` → kill() (TerminateProcess), else terminate() (WM_CLOSE).
    """
    targets = find_process(name=name, pid=pid)
    if not targets:
        raise psutil.NoSuchProcess(pid or 0, name or "no matching process")
    killed: list[int] = []
    for target in targets:
        try:
            proc = psutil.Process(target.pid)
            (proc.kill if force else proc.terminate())
            killed.append(target.pid)
            log.info(f"killed pid={target.pid} name={target.name} force={force}")
        except psutil.NoSuchProcess:
            continue
    if killed:
        alive_procs = [psutil.Process(p) for p in killed if psutil.pid_exists(p)]
        _gone, alive = psutil.wait_procs(alive_procs, timeout=3)
        for proc in alive:  # force didn't take: last resort
            try:
                proc.kill()
            except psutil.Error:  # noqa: PERF203 — race with process exit
                pass
    return killed


def process_alive(pid: int) -> bool:
    return psutil.pid_exists(pid)


def is_elevated() -> bool:
    """True when running with admin rights (kills of protected procs will fail otherwise)."""
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False
