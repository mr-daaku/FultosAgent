"""security/auth.py — owner checks for Telegram + local API (11 §2).

Telegram: `is_owner(user_id, chat_type)` — id must equal `OWNER_TELEGRAM_ID`
(from `.env`, never hard-coded) AND the chat must be private; denials are
audited (`auth.denied`) and 3 in 10 minutes raise an owner alert flag.
API: `is_api_authorized()` — constant-time bearer compare with `FULTOS_API_TOKEN`.
"""

from __future__ import annotations

import hmac
import time
from collections import deque

from fultos.core.config import ConfigError, require_env
from fultos.core.logger import get_logger
from fultos.storage.db import Database

log = get_logger("security")

WINDOW_S = 600       # 11 §2: 3 denied attempts in 10 minutes → alert
ALERT_THRESHOLD = 3
_denied: deque[float] = deque()  # in-memory attempt timestamps


def owner_id() -> str:
    """Owner's Telegram id from env/.env (ConfigError names the key if missing)."""
    return require_env("OWNER_TELEGRAM_ID").strip()


def is_owner(user_id: int | str | None, chat_type: str | None = None) -> bool:
    """True only for the owner in a private chat (11 §2). Never raises."""
    if user_id is None:
        return False
    if chat_type is not None and chat_type != "private":
        return False  # groups/channels: drop silently
    try:
        return str(user_id).strip() == owner_id()
    except ConfigError:
        log.warning("OWNER_TELEGRAM_ID not configured — rejecting everyone")
        return False


def is_api_authorized(authorization: str | None) -> bool:
    """Bearer-token check for the local API (11 §2), constant-time comparison."""
    if not authorization:
        return False
    try:
        token = require_env("FULTOS_API_TOKEN")
    except ConfigError:
        log.warning("FULTOS_API_TOKEN not configured — API rejects all requests")
        return False
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return False
    return hmac.compare_digest(value.strip(), token)


def register_denied() -> int:
    """Record a denied attempt; returns attempts inside the 10-minute window."""
    now = time.time()
    _denied.append(now)
    while _denied and now - _denied[0] > WINDOW_S:
        _denied.popleft()
    return len(_denied)


def recent_denied() -> int:
    """Denied attempts inside the window right now (no side effects)."""
    now = time.time()
    while _denied and now - _denied[0] > WINDOW_S:
        _denied.popleft()
    return len(_denied)


def should_alert() -> bool:
    """True at >= 3 denied attempts in 10 minutes (11 §2: notify the owner)."""
    return recent_denied() >= ALERT_THRESHOLD


def reset_denied() -> None:
    """Clear the attempt window (owner acknowledged the alert / tests)."""
    _denied.clear()


async def audit_denied(
    db: Database, user_id: int | str | None, *, channel: str = "telegram"
) -> int:
    """Drop-and-audit path: write `auth.denied`, return the alert-window count."""
    from fultos.security import audit  # local import: auth is called before DB wiring

    count = register_denied()
    await audit.record(
        db, actor=channel, action="auth.denied", target=str(user_id),
        detail={"recent": count, "alert": should_alert()},
    )
    if should_alert():
        log.warning(f"{count} denied attempts in {WINDOW_S // 60} min — alert the owner")
    return count
