"""Bounded local cache for programs whose checks passed."""

from hashlib import sha256

from fultos.storage.db import Database
from fultos.utils.time import utcnow_iso


def cache_key(text: str) -> str:
    return sha256(("program-v1:" + text.strip()).encode("utf-8")).hexdigest()


async def read(db: Database, text: str) -> str | None:
    row = await db.fetchone("SELECT program_json FROM intent_cache WHERE key=?", (cache_key(text),))
    return row["program_json"] if row else None


async def save(db: Database, text: str, program: str) -> None:
    await db.execute(
        "INSERT OR REPLACE INTO intent_cache(key, program_json, updated_at) VALUES(?,?,?)",
        (cache_key(text), program, utcnow_iso()),
    )
    await db.execute(
        "DELETE FROM intent_cache WHERE key IN "
        "(SELECT key FROM intent_cache ORDER BY updated_at DESC, key LIMIT -1 OFFSET 256)",
    )
