"""Open an HTTP or HTTPS page in Microsoft Edge."""

from __future__ import annotations

from pydantic import BaseModel, Field

from fultos.drivers.windows.edge_tabs import is_youtube
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent
from fultos.tools.browser._navigation import open_page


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
            url = await open_page(ctx, args.url, youtube=is_youtube(args.url))
        except Exception as exc:  # noqa: BLE001 — a native navigation error is a tool result
            return ToolResult(ok=False, error=f"Could not open Microsoft Edge: {exc}")
        return ToolResult(ok=True, data={"browser": "Microsoft Edge", "url": url})


TOOL = OpenUrl()
