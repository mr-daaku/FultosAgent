"""telegram/formatter.py — MarkdownV2 escaping, 4096 chunking, redaction (05 §5, 13 §3).

`outgoing()` = redact secrets (11 §7) → escape every MarkdownV2 special →
split into ≤4096-char pieces, so each piece is safe to send with
parse_mode=MarkdownV2. A split never leaves a lone trailing backslash
(that would break Telegram's parser).
"""

from __future__ import annotations

import re

from fultos.security import secrets

LIMIT = 4096
_SPECIALS = r"[_*\[\]()~`>#+\-=|{}.!\\]"


def escape(text: str) -> str:
    """Escape all 18 MarkdownV2 special characters (backslash first)."""
    return re.sub(_SPECIALS, r"\\\g<0>", text)


def _odd_trailing_backslashes(text: str) -> bool:
    return (len(text) - len(text.rstrip("\\"))) % 2 == 1


def chunk(text: str, limit: int = LIMIT) -> list[str]:
    """Split `text` into sendable ≤ `limit` pieces, preferring word boundaries."""
    pieces: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        if cut < limit // 2:  # no usable word boundary → hard cut
            cut = limit
        if _odd_trailing_backslashes(rest[:cut]):
            cut -= 1  # keep the escape pair together in the next piece
        if cut <= 0:
            cut = limit  # pathological (limit < 2) — never loop forever
        pieces.append(rest[:cut])
        rest = rest[cut:]
        if rest.startswith(" "):
            rest = rest[1:]  # the boundary space itself is droppable
    if rest:
        pieces.append(rest)
    return pieces


def outgoing(text: str) -> list[str]:
    """Redact → escape → chunk; every piece is MarkdownV2-sendable as-is."""
    return chunk(escape(secrets.redact(text)))
