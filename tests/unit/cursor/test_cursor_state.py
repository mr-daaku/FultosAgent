"""T1.8 — cursor/cursor_state.py: the 05 §4 JSON-lines protocol."""

from __future__ import annotations

import json

from fultos.cursor.cursor_state import (
    STATE_VALUES,
    decode,
    encode,
    is_command,
    is_event,
)


def test_encode_produces_a_newline_terminated_json_object() -> None:
    line = encode("move", x=500, y=500, ms=220, curve="ease")
    assert line.endswith("\n")
    obj = json.loads(line)
    assert obj == {"cmd": "move", "x": 500, "y": 500, "ms": 220, "curve": "ease"}


def test_encode_keeps_unicode_label_text_intact() -> None:
    line = encode("label", text="Save kar raha hoon")
    assert "Save kar raha hoon" in line
    assert decode(line) == {"cmd": "label", "text": "Save kar raha hoon"}


def test_decode_rejects_garbage_without_raising() -> None:
    assert decode("not json") is None
    assert decode("") is None
    assert decode("[1, 2]") is None  # valid JSON, but not a protocol object


def test_decode_accepts_overlay_events() -> None:
    ready = decode('{"evt":"ready"}\n')
    error = decode('{"evt":"error","msg":"boom"}')
    assert ready == {"evt": "ready"} and error is not None
    assert is_event(ready) and is_event(error)
    assert not is_command(ready)


def test_is_command_and_state_values_match_spec() -> None:
    assert is_command({"cmd": "show"})
    assert not is_command({"evt": "ready"})
    assert STATE_VALUES == ("thinking", "typing", "idle", "error")  # 05 §4
