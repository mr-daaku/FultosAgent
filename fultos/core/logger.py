"""core/logger.py — per-category rotating log files with secret redaction.

Implements 15_DEBUGGING §1: `logs/<category>.log`, format
`2026-12-04 14:03:22.101 | INFO  | mouse.click | task=ab12 | message`,
rotation 10 MB × 5, DEBUG on `--debug` (console + files).

Redaction delegates to `fultos.security.secrets.redact` (11 §7: patterns + known
.env values) with these local patterns as a fallback if that import ever fails —
see docs/DECISIONS.md.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from loguru import logger as _loguru

from fultos.utils import paths

ROTATION = "10 MB"
RETENTION = 5

# --- secret redaction --------------------------------------------------------

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"\bnvapi-[A-Za-z0-9_\-]{8,}"), "nvapi-***"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{30,}"), "BOT-TOKEN-***"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer ***"),
    (
        re.compile(r"(?i)\b(token|api[_-]?key|secret|password)(\s*[=:]\s*)\S+"),
        r"\1\2***",
    ),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "HEX-***"),
    (re.compile(r"\b[A-Za-z0-9+/]{48,}={0,2}\b"), "B64-***"),
]


def redact(text: str) -> str:
    """Mask secrets in free text (11 §7): full rules via security.secrets, else local."""
    try:
        from fultos.security.secrets import redact as _full_redact  # lazy: no import cycle

        return _full_redact(text)
    except Exception:  # noqa: BLE001 — logging must never break on a redaction bug
        for pattern, repl in _PATTERNS:
            text = pattern.sub(repl, text)
        return text


# --- formatting & sinks ------------------------------------------------------


def _format(record: Any) -> str:
    extra = record["extra"]
    tool = extra.get("tool") or extra.get("category") or "app"
    task = f"task={extra['task_id']} | " if extra.get("task_id") else ""
    t = record["time"]
    ts = t.strftime("%Y-%m-%d %H:%M:%S.") + f"{t.microsecond // 1000:03d}"
    extra["safe_message"] = redact(str(record["message"]))
    return f"{ts} | {record['level'].name:<5} | {tool} | {task}{{extra[safe_message]}}\n"


_LEVEL = "INFO"
_READY = False
_FILE_SINKS: set[str] = set()


def prune_empty_logs(directory: Path) -> int:
    removed = 0
    for path in directory.glob("*.log"):
        try:
            if not path.is_symlink() and path.is_file() and path.stat().st_size == 0:
                path.unlink()
                removed += 1
        except OSError:
            continue  # Another process may own the file.
    return removed


def setup_logging(level: str = "INFO", debug: bool = False) -> None:
    """Install sinks: logs/core.log (+ per-category on demand), console when debug.

    Idempotent — the first call wins (called once from main.py / --check).
    """
    global _LEVEL, _READY
    if _READY:
        return
    paths.ensure_runtime_dirs()
    removed = prune_empty_logs(paths.LOGS_DIR)
    _LEVEL = "DEBUG" if debug else level.upper()
    _loguru.remove()  # drop loguru's default stderr handler
    _loguru.add(
        paths.log_file("core"),
        format=_format,
        level=_LEVEL,
        rotation=ROTATION,
        retention=RETENTION,
        delay=True,
        filter=lambda rec: rec["extra"].get("category") in {None, "core"},
    )
    _FILE_SINKS.add("core")
    if debug:
        _loguru.add(sys.stderr, format=_format, level="DEBUG", colorize=True)
    _READY = True
    if removed:
        _loguru.info(f"Removed {removed} empty log files")


def get_logger(category: str) -> Any:
    """Return a logger bound to `category`, routing to `logs/<category>.log`.

    First use auto-setups logging with defaults (INFO). Callers may further
    `.bind(tool="mouse.click", task_id="…")`.
    """
    if not _READY:
        setup_logging()
    if category not in _FILE_SINKS:
        _FILE_SINKS.add(category)
        _loguru.add(
            paths.log_file(category),
            format=_format,
            level=_LEVEL,
            rotation=ROTATION,
            retention=RETENTION,
            delay=True,
            filter=lambda rec: rec["extra"].get("category") == category,
        )
    return _loguru.bind(category=category)
