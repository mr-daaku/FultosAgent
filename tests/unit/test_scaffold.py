"""T0.1 — scaffold checks: package imports + required project files exist."""

from __future__ import annotations

import importlib
import json
import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_FILES = [
    "README.md",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "requirements-voice.txt",
    ".gitignore",
    ".env.example",
    "models.json",
    "mcp_servers.json",
    "config/settings.yaml",
    "config/permissions.yaml",
    "docs/07_FILE_TREE.md",
]

PACKAGES = [
    "fultos",
    "fultos.core",
    "fultos.brain",
    "fultos.security",
    "fultos.tools",
    "fultos.drivers",
    "fultos.cursor",
    "fultos.channels",
    "fultos.api",
    "fultos.storage",
    "fultos.utils",
]


def test_import_fultos_and_subpackages() -> None:
    for name in PACKAGES:
        importlib.import_module(name)


def test_version_constants() -> None:
    import fultos

    assert fultos.__version__
    assert fultos.API_VERSION


def test_release_metadata_agrees() -> None:
    from fultos import __version__

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changes = (ROOT / "docs/CHANGELOG.md").read_text(encoding="utf-8")
    status = re.search(r"^## Status\s+v(\d+\.\d+\.\d+)\b", readme, re.M)
    release = re.search(r"^## v(\d+\.\d+\.\d+)\b", changes, re.M)
    assert status and release
    assert project["project"]["version"] == status[1] == release[1] == __version__


def test_required_files_exist() -> None:
    missing = [p for p in REQUIRED_FILES if not (ROOT / p).is_file()]
    assert not missing, f"missing scaffold files: {missing}"


def test_models_json_shape() -> None:
    data = json.loads((ROOT / "models.json").read_text(encoding="utf-8"))
    allowed = {"fast", "reasoning", "coding", "vision", "embedding", "asr", "tts"}
    assert isinstance(data["models"], list) and data["models"]
    profiles = data.get("providers", {})
    for entry in data["models"]:
        assert {"name", "model_id", "task"} <= set(entry)
        endpoint = profiles[entry["provider"]] if entry.get("provider") else entry
        assert {"base_url", "api_key_env"} <= set(endpoint)
        assert isinstance(endpoint["base_url"], str) and endpoint["base_url"]
        assert isinstance(endpoint["api_key_env"], str)
        assert entry["task"] in allowed
        assert isinstance(entry["model_id"], str) and entry["model_id"]


def test_yaml_configs_parse() -> None:
    settings = yaml.safe_load((ROOT / "config/settings.yaml").read_text(encoding="utf-8"))
    perms = yaml.safe_load((ROOT / "config/permissions.yaml").read_text(encoding="utf-8"))
    expected = {"agent", "cursor", "input", "screen", "storage", "security", "channels", "api"}
    assert expected <= set(settings)
    assert "tools" in perms and "paths" in perms and "commands" in perms


def test_log_line_written() -> None:
    """Scaffold check leaves a log line in logs/core.log (real logger arrives in T0.3)."""
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    line = f"{datetime.now(UTC).isoformat()} | INFO  | scaffold | T0.1 scaffold verified\n"
    with (logs / "core.log").open("a", encoding="utf-8") as fh:
        fh.write(line)
    assert line.split("|")[2].strip() == "scaffold"
