"""security/audit.py — append-only audit trail writer/reader (11 §9, 04 §2).

Thin wrapper over `storage/repositories/audit_repo`: redacts details (11 §7)
before they touch the DB, and keeps `audit_log` the single append-only history
for `/history` and `GET /tasks/{id}`. No update/delete exists here — by design.
"""

from __future__ import annotations

import json
from typing import Any

from fultos.core.logger import get_logger
from fultos.security.secrets import redact_obj
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo

log = get_logger("security")


async def record(
    db: Database,
    *,
    actor: str,
    action: str,
    target: str | None = None,
    detail: Any = None,
    risk: int = 0,
    task_id: str | None = None,
) -> int:
    """Append one redacted audit row; returns its id. Never raises into the caller."""
    detail_json = None
    if detail is not None:
        detail_json = json.dumps(redact_obj(detail), ensure_ascii=False, default=str)
    row_id = await audit_repo.add(
        db,
        actor=actor,
        action=action,
        target=target,
        detail_json=detail_json,
        risk=risk,
        task_id=task_id,
    )
    log.debug(f"audit {action} target={target} actor={actor} id={row_id}")
    return row_id


async def history(
    db: Database, *, limit: int = 100, action: str | None = None, actor: str | None = None
) -> list[dict[str, Any]]:
    """Newest-first audit rows (read-only; retention job lands in T2.6)."""
    return await audit_repo.query(db, limit=limit, action=action, actor=actor)
