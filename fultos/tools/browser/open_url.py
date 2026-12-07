"""Open an HTTP or HTTPS page in Microsoft Edge."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.windows import edge
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class UrlParams(BaseModel):
    url: str = Field(min_length=1, max_length=4096, description="HTTP or HTTPS URL to open")


class OpenUrl(Tool[UrlParams]):
    name = "browser.open_url"
    description = "Open a page in Microsoft Edge, including direct youtube.com/watch links."
    risk = Risk.MEDIUM
    Params = UrlParams

    async def run(self, args: UrlParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)
        try:
            url = await asyncio.to_thread(edge.open_url, args.url)
        except (OSError, ValueError) as exc:
            return ToolResult(ok=False, error=f"Could not open Microsoft Edge: {exc}")
        return ToolResult(ok=True, data={"browser": "Microsoft Edge", "url": url})


TOOL = OpenUrl()
