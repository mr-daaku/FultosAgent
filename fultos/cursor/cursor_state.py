"""cursor/cursor_state.py — overlay JSON-lines protocol (05 §4, 03 §4).

Commands flow core → overlay on the child's stdin; events flow overlay → core
on its stdout (`{"evt":"ready"}` / `{"evt":"error","msg":…}`). A side that
receives garbage never crashes: `decode` returns None and logs the line.
"""

from __future__ import annotations

import json
from typing import Any

from fultos.core.logger import get_logger

log = get_logger("cursor")

#: visual states from 02 §2 (hidden = window not shown, no message needed)
STATES = ("idle", "moving", "clicking", "typing", "thinking", "error")
#: `state` values the protocol accepts (05 §4)
STATE_VALUES = ("thinking", "typing", "idle", "error")
CURVES = ("linear", "ease")
EVENTS = ("ready", "error")


def encode(cmd: str, **fields: Any) -> str:
    """One command as a JSON line (trailing newline = stdin record)."""
    return json.dumps({"cmd": cmd, **fields}, ensure_ascii=False) + "\n"


def decode(line: str) -> dict[str, Any] | None:
    """One protocol line → dict; None when it isn't a JSON object."""
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        log.debug(f"protocol: bad line {line.strip()[:80]!r}")
        return None
    if not isinstance(obj, dict):
        log.debug(f"protocol: non-object line {line.strip()[:80]!r}")
        return None
    return obj


def is_event(obj: dict[str, Any]) -> bool:
    """Overlay → core messages carry a string `evt` (05 §4)."""
    return isinstance(obj.get("evt"), str)


def is_command(obj: dict[str, Any]) -> bool:
    """Core → overlay messages carry a string `cmd` (05 §4)."""
    return isinstance(obj.get("cmd"), str)
