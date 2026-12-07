"""Map standalone desktop requests to a single gated native tool."""

from __future__ import annotations

import re

from fultos.core.logger import get_logger
from fultos.drivers.windows import known_folders
from fultos.drivers.windows.edge import requested_url
from fultos.drivers.windows.start_menu import requested_app
from fultos.integrations.openai_compat import ToolCall

log = get_logger("agent")
DOWNLOADS = re.compile(
    r"(?:open (?:the )?)?downloads(?: folder)?(?: (?:kholo|khol do|open karo))?"
    r"(?:[.!]? verify file explorer ka title downloads hai)?"
)
YOUTUBE_SEARCH = re.compile(
    r"(?:edge mei?n? )?youtube(?:\.com)? pe (.+?) search karo"
    r"(?:[.!]? search results(?: ka title)? verify karo)?"
)


def direct_call(text: str) -> tuple[ToolCall, str] | None:
    if url := requested_url(text):
        return ToolCall("open-page", "browser.open_url", {"url": url}), (
            f"Opened {url} in Microsoft Edge."
        )
    if app := requested_app(text):
        return ToolCall("open-app", "windows.open_app", {"app_path": app}), f"Opened {app}."
    normalized = " ".join(text.casefold().strip().rstrip(".!?").split())
    if match := YOUTUBE_SEARCH.fullmatch(normalized):
        query = match[1]
        if not re.search(r"\b(?:aur|then)\b", query):
            args = {"query": query, "site": "youtube"}
            return ToolCall("youtube-search", "browser.web_search", args), (
                f"YouTube results for {query} opened in Microsoft Edge."
            )
    if DOWNLOADS.fullmatch(normalized):
        try:
            folder = known_folders.downloads()
        except OSError as exc:
            log.warning(str(exc))
            return None
        return ToolCall("open-downloads", "windows.open_app", {"app_path": str(folder)}), (
            "Downloads folder opened in File Explorer."
        )
    return None
