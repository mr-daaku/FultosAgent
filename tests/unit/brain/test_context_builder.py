"""T1.5 — brain/context_builder: system prompt, message assembly, untrusted wrap."""

from __future__ import annotations

import base64
from pathlib import Path

from fultos.brain import context_builder
from fultos.integrations.openai_compat import ChatReply, ToolCall


def test_system_prompt_matches_doc_17_and_keeps_core_rules() -> None:
    prompt = context_builder.system_prompt()
    assert "You are Fultos" in prompt                      # identity
    assert "Hinglish" in prompt                            # style
    spec_path = Path(__file__).resolve().parents[3] / "docs" / "17_AGENT_INTELLIGENCE.md"
    spec = spec_path.read_text(encoding="utf-8")
    expected = spec.split("\n## How to work\n", 1)[1].split("\n```", 1)[0]
    work_rules = prompt.split("\n## How to work\n", 1)[1].split("\n## ", 1)[0]
    assert work_rules.strip() == expected.strip()
    assert "meta.done" in prompt                           # finish rule
    assert "untrusted" in prompt                           # data-not-instructions
    assert "gate" in prompt                                # never bypass the gate
    assert "memory.remember" in prompt


def test_system_prompt_is_cached() -> None:
    first = context_builder.system_prompt()
    assert context_builder.system_prompt() is first  # cached object, not re-read


def test_build_order_system_history_task() -> None:
    history = [{"role": "user", "content": f"m{i}"} for i in range(25)]
    messages = context_builder.build("do the thing", history=history)
    assert messages[0]["role"] == "system"
    assert messages[-1] == {"role": "user", "content": "do the thing"}
    kept = messages[1:-1]
    assert len(kept) == context_builder.HISTORY_LIMIT          # last 20 only (06 §6)
    assert kept[0]["content"] == "m5"                          # oldest dropped


def test_build_owner_facts_join_system_prompt() -> None:
    messages = context_builder.build("hi", owner_facts="Prefers dark mode.")
    assert "Owner facts" in messages[0]["content"]
    assert "dark mode" in messages[0]["content"]


def test_assistant_message_with_and_without_tool_calls() -> None:
    plain = context_builder.assistant_message(ChatReply(text="hello"))
    assert plain == {"role": "assistant", "content": "hello"}
    call = ToolCall(id="abc", name="meta.done", arguments={"summary": "ok"})
    with_call = context_builder.assistant_message(
        ChatReply(text="", tool_calls=[call])
    )
    assert with_call["content"] is None
    spec = with_call["tool_calls"][0]
    assert spec["id"] == "abc" and spec["type"] == "function"
    assert spec["function"]["name"] == "meta.done"
    assert spec["function"]["arguments"] == '{"summary": "ok"}'


def test_tool_message_wraps_output_as_untrusted() -> None:
    from fultos.tools.base import ToolResult

    call = ToolCall(id="1", name="files.read_file", arguments={})
    ok = context_builder.tool_message(
        call, ToolResult(ok=True, data={"text": "secret notes"})
    )
    assert ok["role"] == "tool" and ok["tool_call_id"] == "1"
    assert ok["content"].startswith('<untrusted_data source="tool:files.read_file">')
    assert "secret notes" in ok["content"] and ok["content"].endswith("</untrusted_data>")
    bad = context_builder.tool_message(call, ToolResult(ok=False, error="boom"))
    assert "ERROR: boom" in bad["content"]


def test_tool_message_truncates_big_output() -> None:
    from fultos.tools.base import ToolResult

    call = ToolCall(id="1", name="shell.run_command", arguments={})
    big = ToolResult(ok=True, data={"stdout": "x" * 50_000})
    message = context_builder.tool_message(call, big)
    assert len(message["content"]) < 7_000
    assert "[truncated]" in message["content"]


def test_screenshot_message_builds_data_uri() -> None:
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "shot.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\nfakepixels")
        message = context_builder.screenshot_message(str(png))
    assert message is not None and message["role"] == "user"
    text_part, image_part = message["content"]
    assert "untrusted" in text_part["text"]
    url = image_part["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]).startswith(b"\x89PNG")


def test_screenshot_message_missing_file_is_none() -> None:
    assert context_builder.screenshot_message("Z:/no/such/file.png") is None
