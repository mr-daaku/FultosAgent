"""Fake OpenAI-compatible server for tests (07: tests/fakes/fake_llm.py).

Scripted HTTP endpoint on 127.0.0.1 — tests enqueue `(status, body)` responses
(or `"sse"` chunks for streaming) and inspect every request the client sent.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def completion_body(
    content: str | None = "hello",
    tool_calls: list[dict[str, Any]] | None = None,
    model: str = "fake-model-1",
    usage: tuple[int, int] = (10, 5),
) -> dict[str, Any]:
    """A well-formed /chat/completions JSON body."""
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = [
            {"id": c.get("id", "call_1"), "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c.get("arguments", {}))}}
            for c in tool_calls
        ]
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": 1,
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1],
                  "total_tokens": sum(usage)},
    }


def sse_chunks(text: str, model: str = "fake-model-1") -> list[dict[str, Any]]:
    """Streaming chunks: one per character, then a finish chunk (plus [DONE] wire)."""
    chunks = [
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": model,
         "choices": [{"index": 0, "delta": {"content": ch}, "finish_reason": None}]}
        for ch in text
    ]
    chunks.append({"id": "c", "object": "chat.completion.chunk", "created": 1, "model": model,
                   "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    return chunks


class FakeNIM:
    """Threaded fake server. `responses` = FIFO of specs:

    - {"status": int, "body": dict}  → JSON reply
    - {"status": int, "sse": [dict]} → streamed event reply (plus `data: [DONE]`)
    - {"status": int, "sleep": float} → delay before replying (timeout tests)
    """

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.responses: list[dict[str, Any]] = []
        handler = self._make_handler()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 — http.server API
                import time

                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw or b"{}")
                except json.JSONDecodeError:
                    body = {"_raw": raw.decode("utf-8", "replace")}
                fake.requests.append({"path": self.path, "body": body})
                spec = fake.responses.pop(0) if fake.responses else {
                    "status": 200, "body": completion_body()}
                if "sleep" in spec:
                    time.sleep(spec["sleep"])
                if "sse" in spec:
                    self._send_sse(spec.get("status", 200), spec["sse"])
                else:
                    self._send_json(spec.get("status", 200),
                                    spec.get("body", completion_body()))

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_sse(self, status: int, chunks: list[dict[str, Any]]) -> None:
                events = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
                events += "data: [DONE]\n\n"
                data = events.encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args: Any) -> None:  # keep test output quiet
                pass

        return Handler


# --- in-process scripted LLM (brain loop / scenario tests, T1.5) ------------


def tool_call_reply(name: str, arguments: dict[str, Any], call_id: str = "c1") -> Any:
    """ChatReply that asks for exactly one tool call."""
    from fultos.integrations.openai_compat import ChatReply, ToolCall

    return ChatReply(
        text="", tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)],
        finish_reason="tool_calls",
    )


def text_reply(text: str) -> Any:
    """ChatReply with only the final answer text."""
    from fultos.integrations.openai_compat import ChatReply

    return ChatReply(text=text, finish_reason="stop")


class ScriptedLLM:
    """Replays pre-built ChatReply objects in order; records every chat() kwargs.

    Raises AssertionError when exhausted — the loop must not ask for an extra
    step after the script's last reply (this is how tests prove `meta.done`
    terminates the loop).
    """

    def __init__(self, replies: list[Any]) -> None:
        from fultos.integrations.openai_compat import Usage

        self._replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.usage = Usage()

    async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> Any:
        self.calls.append({"messages": messages, **kwargs})
        if not self._replies:
            raise AssertionError("ScriptedLLM exhausted — loop ran an extra step")
        reply = self._replies.pop(0)
        usage = getattr(reply, "usage", None)
        if usage is not None:
            self.usage.tokens_in += usage.tokens_in
            self.usage.tokens_out += usage.tokens_out
        return reply
