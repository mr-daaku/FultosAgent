"""telegram/auth.py — owner-only gate for every Telegram update (11 §2, 05 §5).

Silent drop for strangers: no reply, `auth.denied` audit row, alert flag after
3 denials in 10 minutes (all handled by `security/auth.py`).
"""

from __future__ import annotations

from fultos.core.logger import get_logger
from fultos.security import auth
from fultos.storage.db import Database

log = get_logger("security")


async def authorize(
    user_id: int | None, chat_type: str | None, db: Database | None
) -> bool:
    """True = owner in a private chat. False = drop silently (audited)."""
    if auth.is_owner(user_id, chat_type):
        return True
    if db is not None:
        count = await auth.audit_denied(db, user_id)
        log.warning(f"non-owner message from {user_id} dropped (denied #{count})")
    else:
        log.warning(f"non-owner message from {user_id} dropped (no db to audit)")
    return False
