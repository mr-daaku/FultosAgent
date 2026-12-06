"""T1.2 — secrets: value + pattern redaction, recursive payloads (11 §7)."""

from __future__ import annotations

import pytest

from fultos.security import secrets


@pytest.fixture(autouse=True)
def fresh_cache():
    secrets._VALUES = None  # rebuild the value cache per test
    yield
    secrets._VALUES = None


def test_patterns_mask_common_secret_shapes() -> None:
    assert secrets.redact("key sk-abcdefghijklmnop") == "key sk-***"
    assert secrets.redact("nvapi-0123456789abcdef") == "nvapi-***"
    assert secrets.redact(
        "token 1234567890:AAHdqTcvCH1vGWJxfjOFWmkAAAAAAAAAA"
    ) == "token BOT-TOKEN-***"
    assert secrets.redact("Bearer abcdef123456") == "Bearer ***"
    assert secrets.redact("api_key: supersecret123") == "api_key: ***"
    assert secrets.redact("hash " + "a1b2" * 12) == "hash HEX-***"


def test_known_env_values_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY_VISION", "my-own-key-value-999")
    secrets._VALUES = None
    text = "request failed with key my-own-key-value-999 in url"
    redacted = secrets.redact(text)
    assert "my-own-key-value-999" not in redacted
    assert "***" in redacted
    # a different, similar-looking string stays intact:
    assert "my-own-key-value-998" in secrets.redact("my-own-key-value-998")


def test_dotenv_values_are_known(monkeypatch: pytest.MonkeyPatch) -> None:
    from fultos.utils import paths

    fake_env = paths.PROJECT_ROOT / ".env"  # shipped .env exists (owner-filled)
    if not fake_env.is_file():
        pytest.skip(".env not present")
    values = secrets.secret_values()
    assert any(len(v) >= 6 for v in values)  # bot token / api keys are in there


def test_redact_obj_recurses_into_nested_payloads() -> None:
    payload = {
        "command": "curl -H 'Authorization: Bearer sk-abcdefghijkl'",
        "nested": [{"path": r"C:\proj\a.txt"}, "nvapi-abcdef123456"],
        "count": 3,
        "ok": True,
    }
    result = secrets.redact_obj(payload)
    assert result["count"] == 3 and result["ok"] is True  # non-strings untouched
    assert "sk-abcdefghijkl" not in str(result)
    assert "nvapi-abcdef123456" not in str(result)
    assert result["nested"][0]["path"] == r"C:\proj\a.txt"  # paths untouched


def test_redact_handles_empty_string() -> None:
    assert secrets.redact("") == ""
