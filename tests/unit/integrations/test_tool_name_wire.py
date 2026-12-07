"""Providers (NIM) reject '.' in function names: wire = category__feature,
internal = category.feature."""
from __future__ import annotations

from types import SimpleNamespace

from fultos.integrations import openai_compat as oc


def test_tools_and_history_are_encoded_for_the_wire() -> None:
    tools = [{"type": "function", "function": {"name": "files.list_dir", "parameters": {}}}]
    messages = [
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "shell.run_command", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "shell.run_command", "content": "{}"},
    ]
    assert oc._encode_tools(tools)[0]["function"]["name"] == "files__list_dir"
    encoded = oc._encode_messages(messages)
    assert encoded[0]["tool_calls"][0]["function"]["name"] == "shell__run_command"
    assert encoded[1]["name"] == "shell__run_command"
    assert tools[0]["function"]["name"] == "files.list_dir"
    assert messages[0]["tool_calls"][0]["function"]["name"] == "shell.run_command"
def test_incoming_calls_are_decoded_to_internal_names() -> None:
    raw = [SimpleNamespace(index=0, id="c1",
                           function=SimpleNamespace(name="files__list_dir", arguments="{}"))]
    _text, calls = oc._finish("", raw)
    assert calls[0].name == "files.list_dir"
    _text, calls = oc._finish('{"tool_calls":[{"name":"meta.done","arguments":{}}]}', None)
    assert calls[0].name == "meta.done"
