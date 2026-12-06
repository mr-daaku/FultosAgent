"""Time helpers — ISO-8601 UTC strings everywhere (04_DATABASE §2)."""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow_iso() -> str:
    """Current UTC time as ISO-8601 string, e.g. '2026-12-05T14:03:22.101122+00:00'."""
    return datetime.now(UTC).isoformat()
