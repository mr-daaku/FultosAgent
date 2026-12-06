"""settings_repo — key/value runtime settings (04 §1: value_json). Secrets NEVER here."""

from __future__ import annotations

import json
from typing import Any

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


async def get(db: Database, key: str) -> Any | None:
    row = await db.fetchone("SELECT value_json FROM settings WHERE key = ?", (key,))
    if row is None:
        return None
    return json.loads(row["value_json"])


async def set(db: Database, key: str, value: Any) -> None:
    await db.execute(
        "INSERT INTO settings(key, value_json, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json,"
        " updated_at = excluded.updated_at",
        (key, json.dumps(value, ensure_ascii=False), utcnow_iso()),
    )


async def delete(db: Database, key: str) -> int:
    cur = await db.execute("DELETE FROM settings WHERE key = ?", (key,))
    return cur.rowcount


async def all_settings(db: Database) -> dict[str, Any]:
    rows = await db.fetchall("SELECT key, value_json FROM settings")
    return {row["key"]: json.loads(row["value_json"]) for row in rows}
