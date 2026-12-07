"""Open web pages with Windows' Microsoft Edge protocol."""

from __future__ import annotations

import os
import re
from urllib.parse import quote_plus, urlsplit

_DOMAIN = re.compile(r"(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/#?]\S*)?", re.I)
_OPEN = re.compile(
    r"(?:please )?(?:(?:open|visit|go to) (?:the )?(?:website )?(.+?)|"
    r"(.+?) (?:open(?: karo| kro| kar do)?|kholo|khol do))(?: in (?:microsoft )?edge)?",
    re.I,
)
_SITES = {"youtube": "youtube.com", "you tube": "youtube.com"}


def normalize_url(value: str) -> str:
    url = value.strip()
    if _DOMAIN.fullmatch(url):
        url = "https://" + url
    parts = urlsplit(url)
    if (
        parts.scheme.lower() not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or any(character.isspace() or ord(character) < 32 for character in url)
        or "\\" in url
    ):
        raise ValueError("Enter a valid HTTP or HTTPS web address.")
    return url


def requested_url(text: str) -> str | None:
    """Recognize a standalone 'open this site' command."""
    match = _OPEN.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    url = (match[1] or match[2]).strip("'\" ")
    url = _SITES.get(url.casefold(), url)
    if "://" not in url:
        file_suffixes = (".exe", ".txt", ".md", ".docx", ".ps1", ".csv", ".json")
        if not _DOMAIN.fullmatch(url) or url.casefold().endswith(file_suffixes):
            return None
    try:
        return normalize_url(url)
    except ValueError:
        return None


def open_url(value: str) -> str:
    url = normalize_url(value)
    os.startfile(f"microsoft-edge:{url}")
    return url


def search_url(query: str, youtube: bool = False) -> str:
    encoded = quote_plus(query)
    if youtube:
        return f"https://www.youtube.com/results?search_query={encoded}"
    return f"https://www.bing.com/search?q={encoded}"
