"""T1.1 — openai_compat: fake-server tests for retry/timeout/tools/stream/ReAct (13 §1)."""

from __future__ import annotations

import pytest
from openai import APIStatusError

from fultos.core.config import ModelEntry
from fultos.integrations import openai_compat as oc
from tests.fakes.fake_llm import FakeNIM, completion_body, sse_chunks


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oc, "_backoff", lambda attempt: 0.0)  # keep tests fast


@pytest.fixture
def fake() -> FakeNIM:
    server = FakeNIM()
    yield server
    server.close()


def entry_for(fake: FakeNIM, **overrides) -> ModelEntry:
    data = dict(
        name="test-fast",
        model_id="fake/model-1",
        task="fast",
        base_url=fake.base_url,
        api_key_env="TEST_NIM_KEY",
        timeout_s=5.0,
    )
    data.update(overrides)
    return ModelEntry.model_validate(data)


@pytest.fixture(autouse=True)
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_NIM_KEY", "test-key-not-a-secret")


MESSAGES = [{"role": "user", "content": "hi"}]
TOOLS = [{"type": "function", "function": {
    "name": "mouse.click", "description": "click", "parameters": {"type": "object"}}}]


async def test_chat_success_sends_payload_and_parses_usage(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "body": completion_body(
        content="hi there", model="real-model", usage=(12, 7))})
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES, TOOLS)
    assert reply.text == "hi there"
    assert reply.model == "real-model"
    assert (reply.usage.tokens_in, reply.usage.tokens_out) == (12, 7)
    assert reply.latency_ms >= 0 and reply.finish_reason == "stop"
    sent = fake.requests[0]["body"]
    assert sent["model"] == "fake/model-1"
    assert sent["tools"][0]["function"]["name"] == "mouse__click"
    assert sent["tool_choice"] == "auto"


async def test_tool_calls_are_parsed_to_dict_arguments(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "body": completion_body(
        content=None, tool_calls=[{"name": "mouse.click", "arguments": {"x": 10, "y": 20}}])})
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES, TOOLS)
    assert reply.text == "" and len(reply.tool_calls) == 1
    call = reply.tool_calls[0]
    assert call.name == "mouse.click" and call.arguments == {"x": 10, "y": 20}
    assert call.id == "call_1"


async def test_retries_on_500_then_succeeds(fake: FakeNIM) -> None:
    fake.responses += [{"status": 500, "body": {}},
                       {"status": 200, "body": completion_body(content="recovered")}]
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES)
    assert reply.text == "recovered"
    assert len(fake.requests) == 2  # 1 failure + 1 retry (2 retries allowed)


async def test_retries_on_429(fake: FakeNIM) -> None:
    fake.responses += [{"status": 429, "body": {"error": "rate limited"}},
                       {"status": 200, "body": completion_body(content="ok")}]
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES)
    assert reply.text == "ok" and len(fake.requests) == 2


async def test_client_error_400_is_not_retried(fake: FakeNIM) -> None:
    fake.responses.append({"status": 400, "body": {"error": "bad request"}})
    with pytest.raises(APIStatusError) as exc:
        await oc.CompatClient(entry_for(fake)).chat(MESSAGES)
    assert exc.value.status_code == 400
    assert len(fake.requests) == 1  # 4xx (except 429) = don't retry


async def test_timeout_is_retried_then_raises(fake: FakeNIM) -> None:
    # every attempt hangs past the 0.2 s budget → 3 attempts, then TimeoutError
    fake.responses += [{"status": 200, "sleep": 0.4}] * 3
    client = oc.CompatClient(entry_for(fake, timeout_s=0.2))
    with pytest.raises(Exception, match="timed out|Timeout"):
        await client.chat(MESSAGES)
    assert len(fake.requests) == 3  # initial + 2 retries (13 §1)


async def test_react_json_fallback_when_no_tool_support(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "body": completion_body(
        content='{"tool_calls":[{"name":"mouse.click","arguments":{"x":1,"y":2}}]}')})
    reply = await oc.CompatClient(entry_for(fake, supports_tools=False)).chat(MESSAGES, TOOLS)
    sent = fake.requests[0]["body"]
    assert "tools" not in sent  # no tools param — described in-prompt instead
    assert "Available tools" in sent["messages"][0]["content"]
    assert reply.tool_calls[0].name == "mouse.click"
    assert reply.tool_calls[0].arguments == {"x": 1, "y": 2}


async def test_tagged_tool_reply_from_vision_model(fake: FakeNIM) -> None:
    content = (
        "<tool_call>\n<function=windows__list_windows>\n"
        "<parameter=limit>\n50\n</parameter>\n</function>\n</tool_call>"
    )
    tools = [{"type": "function", "function": {
        "name": "windows.list_windows",
        "parameters": {"properties": {"limit": {"type": "integer"}}},
    }}]
    fake.responses.append({"status": 200, "body": completion_body(content=content)})
    client = oc.CompatClient(entry_for(fake, supports_tools=False))

    reply = await client.chat(MESSAGES, tools)

    assert reply.text == ""
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].name == "windows.list_windows"
    assert reply.tool_calls[0].arguments == {"limit": 50}


async def test_printed_meta_done_is_removed_from_reply(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "body": completion_body(
        content='Screenshot captured.\nmeta.done(summary: "Screenshot taken successfully.")',
    )})
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES, TOOLS)

    assert reply.text == "Screenshot captured."
    assert reply.tool_calls == []


async def test_tagged_tool_must_be_advertised(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "body": completion_body(
        content="<tool_call><function=windows__list_windows></function></tool_call>",
    )})
    with pytest.raises(ValueError, match="invalid tool call"):
        await oc.CompatClient(entry_for(fake)).chat(MESSAGES, TOOLS)


async def test_streaming_forwards_deltas_and_reassembles(fake: FakeNIM) -> None:
    fake.responses.append({"status": 200, "sse": sse_chunks("Hello world")})
    deltas: list[str] = []
    reply = await oc.CompatClient(entry_for(fake)).chat(
        MESSAGES, on_delta=deltas.append)
    assert "".join(deltas) == "Hello world"
    assert reply.text == "Hello world" and reply.finish_reason == "stop"


async def test_streaming_tool_call_fragments_merge(fake: FakeNIM) -> None:
    chunks = [
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {"tool_calls": [
             {"index": 0, "id": "call_9",
              "function": {"name": "mouse.click", "arguments": ""}}]},
             "finish_reason": None}]},
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {"tool_calls": [
             {"index": 0, "function": {"arguments": '{"x": 5}'}}]}, "finish_reason": None}]},
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    fake.responses.append({"status": 200, "sse": chunks})
    reply = await oc.CompatClient(entry_for(fake)).chat(MESSAGES, on_delta=lambda _d: None)
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].id == "call_9"
    assert reply.tool_calls[0].arguments == {"x": 5}
    assert reply.finish_reason == "tool_calls"
