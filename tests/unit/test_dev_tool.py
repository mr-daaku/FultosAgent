"""T1.1 — scripts/dev_tool.py: --llm-smoke pings models (09 T1.1 live-smoke harness)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from fultos.core.config import ModelEntry
from tests.fakes.fake_llm import FakeNIM, completion_body

ROOT = Path(__file__).resolve().parents[2]


def _load_dev_tool():
    spec = importlib.util.spec_from_file_location("dev_tool", ROOT / "scripts" / "dev_tool.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


dev_tool = _load_dev_tool()


def test_help_runs_and_documents_smoke_flag() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "dev_tool.py"), "--help"],
        capture_output=True, text=True, cwd=ROOT, timeout=60,
    )
    assert proc.returncode == 0
    assert "--llm-smoke" in proc.stdout


def test_task_command_passes_quoted_text(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import dev_task

    received = []

    async def run(text: str) -> int:
        received.append(text)
        return 3

    monkeypatch.setattr(dev_task, "run", run)
    assert dev_tool.main(["task", "open Notepad then write hello"]) == 3
    assert received == ["open Notepad then write hello"]
    assert dev_tool.main(["task"]) == 2


async def test_ping_reports_placeholder_without_network() -> None:
    entry = ModelEntry.model_validate({
        "name": "fast-main", "model_id": "<model id from provider>", "task": "fast",
        "base_url": "https://x.invalid/v1", "api_key_env": "NVIDIA_API_KEY_FAST"})
    ok, detail = await dev_tool.ping(entry)
    assert ok is False and "placeholder" in detail  # no network attempted


async def test_ping_against_fake_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_NIM_KEY", "test-key-not-a-secret")
    fake = FakeNIM()
    try:
        fake.responses.append({"status": 200, "body": completion_body(
            content="pong", model="real-model", usage=(3, 1))})
        entry = ModelEntry.model_validate({
            "name": "fast-main", "model_id": "prov/m", "task": "fast",
            "base_url": fake.base_url, "api_key_env": "TEST_NIM_KEY"})
        ok, detail = await dev_tool.ping(entry)
        assert ok is True and "OK" in detail and "real-model" in detail
    finally:
        fake.close()


async def test_ping_failure_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_NIM_KEY", "test-key-not-a-secret")
    fake = FakeNIM()
    try:
        fake.responses += [{"status": 500, "body": {}}] * 3
        entry = ModelEntry.model_validate({
            "name": "fast-main", "model_id": "prov/m", "task": "fast",
            "base_url": fake.base_url, "api_key_env": "TEST_NIM_KEY", "timeout_s": 5.0})
        from fultos.integrations import openai_compat as oc

        monkeypatch.setattr(oc, "_backoff", lambda attempt: 0.0)
        ok, detail = await dev_tool.ping(entry)
        assert ok is False and detail.startswith("FAIL")
    finally:
        fake.close()
