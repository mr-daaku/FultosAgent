"""Search the web or YouTube in Microsoft Edge."""

from __future__ import annotations

import asyncio
from typing import Literal

from pydantic import BaseModel, Field

from fultos.drivers.windows import edge
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class SearchParams(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    site: Literal["web", "youtube"] = "web"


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
            url = await asyncio.to_thread(edge.open_url, edge.search_url(
                args.query, youtube=args.site == "youtube",
            ))
        except (OSError, ValueError) as exc:
            return ToolResult(ok=False, error=f"Could not open search in Microsoft Edge: {exc}")
        return ToolResult(ok=True, data={"browser": "Microsoft Edge", "url": url})


TOOL = WebSearch()
