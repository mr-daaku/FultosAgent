"""Search the web or YouTube in Microsoft Edge."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from fultos.drivers.windows import edge
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent
from fultos.tools.browser._navigation import open_page


class SearchParams(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    site: Literal["web", "youtube", "google"] = "web"


class WebSearch(Tool[SearchParams]):
    name = "browser.web_search"
    description = (
        "Open search results in Microsoft Edge. For music and videos set site to youtube. "
        "Returns the search page URL. Use the Edge UI tree to select a playable result."
    )
    risk = Risk.MEDIUM
    Params = SearchParams

    async def run(self, args: SearchParams, ctx: ToolContext) -> ToolResult:
        show_intent(ctx)
        try:
            youtube = args.site == "youtube"
            options = {"google": True} if args.site == "google" else {}
            target = edge.search_url(args.query, youtube=youtube, **options)
            url = await open_page(ctx, target, youtube=youtube)
        except Exception as exc:  # noqa: BLE001 — a native navigation error is a tool result
            return ToolResult(ok=False, error=f"Could not open search in Microsoft Edge: {exc}")
        return ToolResult(ok=True, data={
            "browser": "Microsoft Edge", "url": url,
            "verified_url": ctx.extra.get("verified_edge_url") == url,
        })


TOOL = WebSearch()
