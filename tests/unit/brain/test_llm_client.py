"""T1.1 — llm_client: routing, fallback fail-over, usage accounting, LLMError."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain.llm_client import LLMClient
from fultos.brain.model_router import ModelRouter
from fultos.core.config import ModelEntry
from fultos.core.errors import LLMError
from fultos.integrations.openai_compat import ChatReply
from tests.fakes.fake_llm import FakeNIM, completion_body

ROOT = Path(__file__).resolve().parents[3]
MESSAGES = [{"role": "user", "content": "hi"}]


@pytest.fixture(autouse=True)
def fast_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    from fultos.integrations import openai_compat as oc

    monkeypatch.setattr(oc, "_backoff", lambda attempt: 0.0)


@pytest.fixture(autouse=True)
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_NIM_KEY", "test-key-not-a-secret")


def make(name: str, base_url: str, task: str = "fast",
         fallbacks: list[str] | None = None, model_id: str = "provider/m") -> ModelEntry:
    return ModelEntry.model_validate({
        "name": name, "model_id": model_id, "task": task, "base_url": base_url,
        "api_key_env": "TEST_NIM_KEY", "fallbacks": fallbacks or [], "timeout_s": 5.0,
    })


async def test_chat_happy_path_records_usage_and_logs() -> None:
    fake = FakeNIM()
    try:
        fake.responses.append({"status": 200, "body": completion_body(
            content="done", model="real", usage=(100, 20))})
        client = LLMClient(ModelRouter([make("fast-main", fake.base_url)]))
        reply = await client.chat(MESSAGES, task_text="hello", step=0)
        assert reply.text == "done"
        assert (client.usage.tokens_in, client.usage.tokens_out) == (100, 20)
        prev = client.reset_usage()
        assert (prev.tokens_in, prev.tokens_out) == (100, 20)
        assert client.usage.tokens_in == 0
        content = (ROOT / "logs" / "brain.log").read_text(encoding="utf-8")
        assert "chat ok model=fast-main step=0 in=100 out=20" in content
    finally:
        fake.close()


async def test_fails_over_to_fallback_when_primary_is_down() -> None:
    primary, backup = FakeNIM(), FakeNIM()
    try:
        primary.responses += [{"status": 503, "body": {}}] * 3  # whole chain retries exhausted
        backup.responses.append({"status": 200, "body": completion_body(content="backup says hi")})
        client = LLMClient(ModelRouter([
            make("fast-main", primary.base_url, fallbacks=["backup"]),
            make("backup", backup.base_url),
        ]))
        reply = await client.chat(MESSAGES, task_text="hello")
        assert reply.text == "backup says hi"
        assert len(primary.requests) == 3 and len(backup.requests) == 1
        assert client.usage.tokens_in == 10  # usage counted from the model that answered
    finally:
        primary.close()
        backup.close()


async def test_placeholder_model_is_skipped_with_warning() -> None:
    backup = FakeNIM()
    try:
        backup.responses.append({"status": 200, "body": completion_body(content="ok")})
        placeholder = make("fast-main", "https://unused.invalid/v1",
                           fallbacks=["real"], model_id="<model id from provider>")
        client = LLMClient(ModelRouter([placeholder, make("real", backup.base_url)]))
        reply = await client.chat(MESSAGES, task_text="hi")
        assert reply.text == "ok"
        content = (ROOT / "logs" / "brain.log").read_text(encoding="utf-8")
        assert "placeholder model_id in models.json" in content
    finally:
        backup.close()


async def test_every_model_failing_raises_llmerror_with_details() -> None:
    fake = FakeNIM()
    try:
        fake.responses += [{"status": 500, "body": {}}] * 3
        client = LLMClient(ModelRouter([make("fast-main", fake.base_url)]))
        with pytest.raises(LLMError) as exc:
            await client.chat(MESSAGES, task_text="hi")
        assert "fast-main" in str(exc.value) and "all models failed" in str(exc.value)
        assert exc.value.code == "llm_error"
    finally:
        fake.close()


async def test_tools_are_forwarded_to_the_provider() -> None:
    fake = FakeNIM()
    try:
        fake.responses.append({"status": 200, "body": completion_body()})
        tools = [{"type": "function", "function": {"name": "meta.done",
                                                   "parameters": {"type": "object"}}}]
        client = LLMClient(ModelRouter([make("fast-main", fake.base_url)]))
        await client.chat(MESSAGES, task_text="hi", tools=tools)
        assert fake.requests[0]["body"]["tools"][0]["function"]["name"] == "meta__done"
    finally:
        fake.close()


async def test_explicit_planning_role_and_temperature_reach_provider() -> None:
    fake = FakeNIM()
    try:
        fake.responses.append({"status": 200, "body": completion_body()})
        client = LLMClient(ModelRouter([
            make("fast-main", fake.base_url, model_id="provider/fast"),
            make("reasoning-main", fake.base_url, task="reasoning", model_id="provider/reasoner"),
        ]))
        await client.chat(MESSAGES, role="reasoning", temperature=0.2, json_mode=True)
        assert fake.requests[0]["body"]["model"] == "provider/reasoner"
        assert fake.requests[0]["body"]["temperature"] == 0.2
        assert fake.requests[0]["body"]["response_format"] == {"type": "json_object"}
        await client.close()
    finally:
        fake.close()


async def test_time_budget_keeps_a_slow_primary_from_starving_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def slow(*args: object, **kwargs: object) -> ChatReply:
        await asyncio.Event().wait()
        raise AssertionError("primary should time out")

    async def fallback(*args: object, **kwargs: object) -> ChatReply:
        return ChatReply(text="fallback")

    client = LLMClient(ModelRouter([
        make("primary", "https://primary.invalid/v1", fallbacks=["backup"]),
        make("backup", "https://backup.invalid/v1"),
    ]))
    monkeypatch.setattr(client, "client_for", lambda entry: SimpleNamespace(
        chat=slow if entry.name == "primary" else fallback,
    ))
    assert (await client.chat(MESSAGES, budget_s=0.4)).text == "fallback"


async def test_router_without_models_raises_clear_llmerror() -> None:
    with pytest.raises(LLMError, match="no usable entries"):
        await LLMClient(ModelRouter([])).chat(MESSAGES, task_text="hi")
