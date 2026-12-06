"""screen.screenshot — capture the screen to data/screenshots/<date>/ (PRD FR-3)."""

from __future__ import annotations

import asyncio
from datetime import datetime

from pydantic import BaseModel, Field

from fultos.drivers.screen import capture
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult
from fultos.utils import paths


class ScreenshotParams(BaseModel):
    monitor: int | None = Field(None, description="1-based monitor number (default: all)")
    region: list[int] | None = Field(
        None, min_length=4, max_length=4, description="[x, y, w, h] physical pixels"
    )
    fmt: str = Field("png", pattern="^(png|jpg|jpeg)$", description="Image format")
    max_edge: int | None = Field(
        None, ge=64, le=4096, description="Downscale long edge before saving (vision)"
    )


def _capture(params: ScreenshotParams) -> dict[str, object]:
    region: tuple[int, int, int, int] | None = None
    if params.region:
        x, y, w, h = params.region
        region = (x, y, w, h)
    elif params.monitor is not None:
        from fultos.drivers.screen.monitors import list_monitors

        monitors = list_monitors()
        if not 1 <= params.monitor <= len(monitors):
            raise ValueError(f"monitor {params.monitor} not found (1..{len(monitors)})")
        m = monitors[params.monitor - 1]
        region = (m.left, m.top, m.width, m.height)
    image = capture.grab(region)
    if params.max_edge:
        image = capture.downscale(image, params.max_edge)
    stamp = datetime.now().strftime("%H%M%S_%f")
    folder = paths.screenshot_dir(datetime.now().strftime("%Y-%m-%d"))
    ext = "jpg" if params.fmt in {"jpg", "jpeg"} else "png"
    out = folder / f"{stamp}.{ext}"
    if ext == "jpg":
        image.save(out, format="JPEG", quality=80)  # 13 §1 vision format
    else:
        image.save(out, format="PNG")
    return {"path": str(out), "width": image.width, "height": image.height,
            "bytes": out.stat().st_size}


class Screenshot(Tool[ScreenshotParams]):
    name = "screen.screenshot"
    description = (
        "Take a screenshot (all monitors, one monitor, or a [x,y,w,h] region) "
        "and save it locally. Returns the file path and size."
    )
    risk = Risk.SAFE
    Params = ScreenshotParams
    timeout_s = 15

    async def run(self, args: ScreenshotParams, ctx: ToolContext) -> ToolResult:
        try:
            data = await asyncio.to_thread(_capture, args)
        except Exception as exc:  # noqa: BLE001 — errors are data (03 §10)
            if ctx.log:
                ctx.log.error(f"screenshot failed: {type(exc).__name__}: {exc}")
            return ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        if ctx.log:
            ctx.log.info(f"screenshot {data['width']}x{data['height']} → {data['path']}")
        return ToolResult(ok=True, data=data, screenshot_path=str(data["path"]))


TOOL = Screenshot()
