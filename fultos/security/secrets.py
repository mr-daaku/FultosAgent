"""security/secrets.py — redact known secret values + secret-shaped patterns (11 §7).

Secret VALUES come from `.env` / OS env (never hard-coded); `redact()` masks them
plus common shapes (sk-…, nvapi-…, bot tokens, Bearer, long hex/base64 blobs).
Applied in `core/logger` (lazy import — 11 §7), audit details, Telegram formatter,
and tool outputs. Secrets are never stored in the DB or sent to the LLM.
"""

from __future__ import annotations

import os
import re

from dotenv import dotenv_values

from fultos.utils import paths

#: Env-var names that hold secret values (masked wherever they appear).
_SENSITIVE_NAME = re.compile(r"(?i)(token|api[_-]?key|secret|password|passwd)")

#: Secret shapes (11 §7): prefixes, bot tokens, auth headers, long blobs.
PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"\bnvapi-[A-Za-z0-9_\-]{8,}"), "nvapi-***"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{30,}"), "BOT-TOKEN-***"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer ***"),
    (re.compile(r"(?i)\b(token|api[_-]?key|secret|password)(\s*[=:]\s*)\S+"), r"\1\2***"),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "HEX-***"),
    (re.compile(r"\b[A-Za-z0-9+/]{48,}={0,2}\b"), "B64-***"),
]

_VALUES: tuple[str, ...] | None = None  # cache: read .env once per process
_PROVIDER_KEYS: set[str] = set()


def remember_secret(value: str) -> None:
    """Mask a provider key after it is read from Windows Credential Manager."""
    if value:
        _PROVIDER_KEYS.add(value)


def secret_values() -> tuple[str, ...]:
    """Known secret values from `.env` + sensitive OS env vars (>= 6 chars)."""
    global _VALUES
    if _VALUES is None:
        found: set[str] = set()
        if paths.ENV_FILE.is_file():
            found.update(v for v in dotenv_values(paths.ENV_FILE).values() if v and len(v) >= 6)
        found.update(
            v for k, v in os.environ.items() if _SENSITIVE_NAME.search(k) and len(v) >= 6
        )
        _VALUES = tuple(sorted(found, key=len, reverse=True))  # longest first
    return _VALUES


def redact(text: str) -> str:
    """Mask secret values and secret-shaped substrings in free text (11 §7)."""
    if not text:
        return text
    for value in (*secret_values(), *sorted(_PROVIDER_KEYS, key=len, reverse=True)):
        if value in text:
            text = text.replace(value, "***")
    for pattern, repl in PATTERNS:
        text = pattern.sub(repl, text)
    return text


def redact_obj(obj: object) -> object:
    """Recursively redact strings inside dicts/lists (audit payloads, tool args)."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
