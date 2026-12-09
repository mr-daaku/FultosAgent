"""storage/db.py — SQLite access (WAL, FK ON, busy_timeout) + ordered migration runner.

One `Database` per process (created in core/app.py). Repositories receive it as
their first argument and contain no business logic (04_DATABASE §3).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import aiosqlite

from fultos.core.logger import get_logger
from fultos.utils import paths
from fultos.utils.time import utcnow_iso

log = get_logger("storage")

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def as_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Convert a sqlite3.Row to a plain dict (None passes through)."""
    return dict(row) if row is not None else None


class Database:
    """Thin async wrapper around a single SQLite connection."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.path = Path(db_path) if db_path else paths.db_file("data/fultos.db")
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("database not connected — call await db.connect() first")
        return self._conn

    async def connect(self) -> None:
        """Open the DB, apply PRAGMAs and pending migrations. Idempotent."""
        if self._conn is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self.migrate()
        log.debug(f"database ready: {self.path}")

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def migrate(self) -> list[int]:
        """Apply pending `migrations/NNN_*.sql` files in order; returns applied versions."""
        try:
            rows = await self.fetchall("SELECT version FROM schema_version")
            applied = {int(r["version"]) for r in rows}
        except sqlite3.OperationalError:  # schema_version not created yet (first run)
            applied = set()
        done: list[int] = []
        for file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = int(file.name.split("_", 1)[0])
            if version in applied:
                continue
            ddl = file.read_text(encoding="utf-8")
            script = (
                f"BEGIN IMMEDIATE;\n{ddl}\n"
                "INSERT INTO schema_version(version, applied_at) "
                f"VALUES ({version}, '{utcnow_iso()}');\nCOMMIT;"
            )
            try:
                await self.conn.executescript(script)
            except sqlite3.Error as exc:
                await self.conn.rollback()
                try:
                    concurrent = await self.fetchone(
                        "SELECT version FROM schema_version WHERE version = ?", (version,)
                    )
                except sqlite3.OperationalError:
                    raise exc from None
                if concurrent is None:
                    raise
                continue
            done.append(version)
            log.info(f"applied migration: {file.name}")
        return done

    async def execute(self, sql: str, params: tuple[Any, ...] = ()) -> aiosqlite.Cursor:
        """Run a statement and commit; returns the cursor (rowcount/lastrowid)."""
        cur = await self.conn.execute(sql, params)
        await self.conn.commit()
        return cur

    async def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        cur = await self.conn.execute(sql, params)
        try:
            return as_dict(await cur.fetchone())
        finally:
            await cur.close()

    async def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        cur = await self.conn.execute(sql, params)
        try:
            return [as_dict(row) for row in await cur.fetchall()]  # type: ignore[misc]
        finally:
            await cur.close()
