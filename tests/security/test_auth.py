"""T1.2 — auth: owner whitelist, private chat, bearer token, denied-attempt alert."""

from __future__ import annotations

from pathlib import Path

import pytest

from fultos.core import logger as logger_mod
from fultos.security import auth, secrets
from fultos.storage.db import Database


@pytest.fixture(autouse=True)
def clean_window() -> None:
    auth.reset_denied()
    yield
    auth.reset_denied()


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "auth.db")
    await database.connect()
    yield database
    await database.close()


def test_is_owner_only_for_owner_in_private_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "424242")
    assert auth.is_owner(424242) is True
    assert auth.is_owner("424242", "private") is True
    assert auth.is_owner(999999) is False            # stranger
    assert auth.is_owner(424242, "group") is False   # not private → drop (11 §2)
    assert auth.is_owner(424242, "supergroup") is False
    assert auth.is_owner(None) is False


def test_is_owner_false_when_owner_id_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(auth, "require_env", _missing)  # simulate ConfigError path
    assert auth.is_owner(424242) is False


def _missing(name: str) -> str:
    from fultos.core.config import ConfigError

    raise ConfigError(f"Missing key '{name}'")


def test_api_bearer_token_constant_time_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FULTOS_API_TOKEN", "secret-token-abc")
    assert auth.is_api_authorized("Bearer secret-token-abc") is True
    assert auth.is_api_authorized("bearer secret-token-abc") is True  # scheme case-ins.
    assert auth.is_api_authorized("Bearer wrong-token") is False
    assert auth.is_api_authorized("Basic secret-token-abc") is False
    assert auth.is_api_authorized(None) is False
    assert auth.is_api_authorized("Bearer ") is False


def test_three_denied_attempts_in_window_trigger_alert() -> None:
    assert auth.register_denied() == 1
    assert auth.register_denied() == 2
    assert auth.should_alert() is False
    assert auth.register_denied() == 3
    assert auth.should_alert() is True       # 11 §2: alert the owner
    auth.reset_denied()
    assert auth.recent_denied() == 0 and auth.should_alert() is False


async def test_audit_denied_writes_auth_row(db: Database) -> None:
    count = await auth.audit_denied(db, 999999)
    assert count == 1
    from fultos.storage.repositories import audit_repo

    rows = await audit_repo.query(db, action="auth.denied")
    assert len(rows) == 1 and rows[0]["target"] == "999999"
    assert rows[0]["actor"] == "telegram"


def test_logger_redaction_delegates_to_security_secrets() -> None:
    # 11 §7: logger applies secrets.redact (patterns + known .env values)
    assert logger_mod.redact("key nvapi-abcdef123456") == "key nvapi-***"
    assert logger_mod.redact("Bearer supersecretvalue123") == "Bearer ***"
    # known .env values are masked too (cache reset so the test sees its own env):
    secrets._VALUES = None
    monkey_value = "ABCDEFGH123456"  # 14 chars, not matched by shape patterns
    import os

    os.environ["TEST_FAKE_SECRET_KEY"] = monkey_value
    try:
        assert monkey_value not in secrets.redact(f"leak {monkey_value} here")
    finally:
        del os.environ["TEST_FAKE_SECRET_KEY"]
        secrets._VALUES = None
