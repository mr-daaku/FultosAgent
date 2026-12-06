"""system.system_info — CPU/RAM/disk/battery snapshot (PRD FR-7, SAFE 11 §3)."""

from __future__ import annotations

import asyncio
import platform
import time
from typing import Any

import psutil
from pydantic import BaseModel

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


def _gb(value: float) -> float:
    return round(value / 1e9, 1)


def _snapshot() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    disks: list[dict[str, Any]] = []
    for part in psutil.disk_partitions(all=False):
        if not part.fstype:  # optical/floppy stubs
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (OSError, PermissionError):
            continue
        disks.append({
            "device": part.device,
            "mount": part.mountpoint,
            "total_gb": _gb(usage.total),
            "used_gb": _gb(usage.used),
            "percent": usage.percent,
        })
    battery = psutil.sensors_battery()
    return {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "cpu": {
            "percent": psutil.cpu_percent(interval=0.2),
            "physical_cores": psutil.cpu_count(logical=False),
            "logical_cores": psutil.cpu_count(logical=True),
        },
        "ram": {"total_gb": _gb(vm.total), "available_gb": _gb(vm.available),
                "percent": vm.percent},
        "disks": disks,
        "battery": None if battery is None else {
            "percent": battery.percent, "plugged": battery.power_plugged,
        },
        "uptime_h": round((time.time() - psutil.boot_time()) / 3600, 1),
    }


class SystemInfoParams(BaseModel):
    pass


class SystemInfo(Tool[SystemInfoParams]):
    name = "system.system_info"
    description = "CPU, RAM, disk and battery usage snapshot. Read-only."
    risk = Risk.SAFE
    Params = SystemInfoParams
    timeout_s = 15

    async def run(self, args: SystemInfoParams, ctx: ToolContext) -> ToolResult:
        try:
            data = await asyncio.to_thread(_snapshot)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.debug(
                f"system_info cpu={data['cpu']['percent']}% ram={data['ram']['percent']}%"
            )
        return ToolResult(ok=True, data=data)


TOOL = SystemInfo()
