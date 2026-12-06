"""T0.3 — per-category logger: routing, format, rotation config, secret redaction."""

from __future__ import annotations

import re
from pathlib import Path

from fultos.core import logger as core_logger
from fultos.core.logger import get_logger, redact, setup_logging

ROOT = Path(__file__).resolve().parents[2]
LINE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \| \w{4,5}\s+\| [\w.]+ \| (task=\S+ \| )?.+$"
)


def test_writes_to_mouse_log() -> None:
    log = get_logger("mouse")
    log.bind(tool="mouse.click", task_id="ab12").info("clicked (812,440) via uia in 38ms")
    content = (ROOT / "logs" / "mouse.log").read_text(encoding="utf-8")
    assert "clicked (812,440) via uia in 38ms" in content
    assert "mouse.click" in content
    assert "task=ab12" in content
    assert LINE_RE.search(content.splitlines()[-1]), content.splitlines()[-1]


def test_category_routing_keeps_core_log_separate() -> None:
    get_logger("keyboard").bind(tool="keyboard.type_text").info("typed hello")
    mouse = (ROOT / "logs" / "mouse.log").read_text(encoding="utf-8")
    assert "typed hello" not in mouse


def test_secret_redaction_in_log_file() -> None:
    get_logger("mouse").info("auth failed for nvapi-abcdef1234567890xyz and Bearer abc.def-123")
    content = (ROOT / "logs" / "mouse.log").read_text(encoding="utf-8")
    assert "nvapi-abcdef1234567890xyz" not in content
    assert "nvapi-***" in content
    assert "Bearer abc.def-123" not in content
    assert "Bearer ***" in content


def test_redact_patterns() -> None:
    assert redact("key sk-1234567890ab done") == "key sk-*** done"
    assert redact("password=hunter22") == "password=***"
    assert redact("token: abc123") == "token: ***"
    # non-secrets untouched
    assert redact("clicked (812,440) in 38ms") == "clicked (812,440) in 38ms"


def test_rotation_config_and_no_duplicate_sinks() -> None:
    assert core_logger.ROTATION == "10 MB"
    assert core_logger.RETENTION == 5
    before = len(core_logger._FILE_SINKS)
    get_logger("mouse")
    get_logger("mouse")
    assert len(core_logger._FILE_SINKS) == before  # second call adds no sink


def test_setup_logging_idempotent() -> None:
    setup_logging()
    setup_logging()
    assert core_logger._READY is True


def test_log_line_written() -> None:
    get_logger("core").info("T0.3 logger verified")
    content = (ROOT / "logs" / "core.log").read_text(encoding="utf-8")
    assert "T0.3 logger verified" in content
