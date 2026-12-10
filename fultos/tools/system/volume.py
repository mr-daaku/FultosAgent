"""Set and read back the default Windows playback volume."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult


class VolumeParams(BaseModel):
    level: int = Field(ge=0, le=100, description="Desired volume percentage")


def volume(level: int | None = None) -> int:
    import pythoncom
    from pycaw.pycaw import AudioUtilities

    pythoncom.CoInitialize()
    endpoint = None
    try:
        endpoint = AudioUtilities.GetSpeakers().EndpointVolume
        if level is not None:
            endpoint.SetMasterVolumeLevelScalar(level / 100, None)
        return round(endpoint.GetMasterVolumeLevelScalar() * 100)
    finally:
        endpoint = None
        pythoncom.CoUninitialize()


class Volume(Tool[VolumeParams]):
    name = "system.volume"
    description = "Set the Windows default speaker volume and verify the actual level."
    risk = Risk.LOW
    Params = VolumeParams
    timeout_s = 3

    async def run(self, args: VolumeParams, ctx: ToolContext) -> ToolResult:
        try:
            actual = await asyncio.to_thread(volume, args.level)
        except Exception as exc:  # noqa: BLE001 — missing audio output is a tool error
            return ToolResult(ok=False, error=f"Windows playback volume: {type(exc).__name__}")
        if actual != args.level:
            return ToolResult(ok=False, error=f"Windows reported volume {actual}%.")
        if ctx.log:
            ctx.log.info(f"Windows volume verified at {actual}%")
        return ToolResult(ok=True, data={"level": actual})


TOOL = Volume()
