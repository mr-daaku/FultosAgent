"""Provider profiles in models.json and credentials in Windows Credential Manager."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, field_validator

from fultos.utils import paths


@dataclass(frozen=True)
class Preset:
    name: str
    base_url: str
    api_key_env: str


PRESETS = {
    "groq": Preset("Groq", "https://api.groq.com/openai/v1", "MODELS_GROQ_API_KEY"),
    "openrouter": Preset("OpenRouter", "https://openrouter.ai/api/v1", "MODELS_OPENROUTER_API_KEY"),
    "agentrouter": Preset(
        "AgentRouter", "https://agentrouter.org/v1", "MODELS_AGENTROUTER_API_KEY",
    ),
    "nvidia": Preset(
        "NVIDIA NIM", "https://integrate.api.nvidia.com/v1", "MODELS_NVIDIA_API_KEY",
    ),
    "openai": Preset("OpenAI", "https://api.openai.com/v1", "MODELS_OPENAI_API_KEY"),
    "anthropic": Preset(
        "Anthropic", "https://api.anthropic.com/v1", "MODELS_ANTHROPIC_API_KEY",
    ),
    "gemini": Preset(
        "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
        "MODELS_GEMINI_API_KEY",
    ),
    "custom": Preset("Custom", "", ""),
}
CHAT_ROLES = ("fast", "reasoning", "coding", "vision")
SERVICE = "FultosAgent provider keys"


def env_name(provider: str) -> str:
    scope = re.sub(r"[^A-Z0-9]+", "_", provider.upper()).strip("_")
    return f"MODELS_{scope}_API_KEY" if scope else "MODELS_API_KEY"


def credential_names(name: str) -> tuple[str, ...]:
    if name.startswith("NVIDIA_API_KEY"):
        name = name.replace("NVIDIA_API_KEY", "MODELS_API_KEY", 1)
    if name.startswith("MODELS_API_KEY"):
        return tuple(dict.fromkeys((name, name.replace("MODELS_API_KEY", "NVIDIA_API_KEY", 1),
                                    "MODELS_API_KEY", "NVIDIA_API_KEY")))
    if name == "MODELS_NVIDIA_API_KEY":
        return (name, "MODELS_API_KEY", "NVIDIA_API_KEY")
    if name.startswith("MODELS_") and name.endswith("_API_KEY"):
        return (name, name.removeprefix("MODELS_"))
    return (f"MODELS_{name}", name) if name.endswith("_API_KEY") else (name,)


class Profile(BaseModel):
    base_url: str
    api_key_env: str = ""
    credential_ref: str = ""

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parts = urlsplit(value)
        if (
            parts.scheme not in ("https", "http")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
            or any(char.isspace() for char in value)
            or "\\" in value
        ):
            raise ValueError("Enter an HTTP or HTTPS API base URL without credentials or a query.")
        return value


def read_document(path: Path | None = None) -> dict[str, Any]:
    with (path or paths.MODELS_FILE).open(encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError("models.json must contain an object.")
    return value


def resolve_entries(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    raw = doc.get("models")
    if not isinstance(raw, list) or not raw or not all(isinstance(row, dict) for row in raw):
        raise ValueError("models.json must contain at least one model entry.")
    profiles, routes = doc.get("providers", {}), doc.get("routes", {})
    if not isinstance(profiles, dict) or not isinstance(routes, dict):
        raise ValueError("providers and routes must be JSON objects.")
    profiles = {name: Profile.model_validate(profile) for name, profile in profiles.items()}
    entries = []
    for row in raw:
        entry = dict(row)
        name = entry.get("provider")
        if name:
            if not isinstance(name, str) or name not in profiles:
                raise ValueError("A model refers to an unknown provider profile.")
            entry.update(profiles[name].model_dump())
        entries.append(entry)
    routes = {role: name for role, name in routes.items() if role != "asr" or name is not None}
    for role, name in routes.items():
        if not any(row.get("name") == name and row.get("task") == role for row in entries):
            raise ValueError(f"The selected {role} model must be configured for that role.")
    return entries, routes


def save_document(
    document: dict[str, Any], previous: dict[str, Any], path: Path | None = None
) -> None:
    from fultos.core.config import parse_models

    path = path or paths.MODELS_FILE
    parse_models(document)
    if read_document(path) != previous:
        raise ValueError("Model settings changed on disk. Reopen settings and try again.")
    staging = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as stream:
            staging = Path(stream.name)
            json.dump(document, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(staging, path)
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)


def _keyring() -> Any:
    from keyring.backends.Windows import WinVaultKeyring

    return WinVaultKeyring()


def _credential_name(provider: str, url: str, reference: str) -> str:
    scope = hashlib.sha256(url.rstrip("/").encode()).hexdigest()[:24]
    return f"{provider}:{scope}:{reference}"


def get_key(provider: str, url: str, reference: str) -> str | None:
    return _keyring().get_password(SERVICE, _credential_name(provider, url, reference))


def _delete_key(provider: str, url: str, reference: str) -> None:
    if reference:
        try:
            _keyring().delete_password(SERVICE, _credential_name(provider, url, reference))
        except Exception:  # noqa: BLE001 — a replaced credential cannot block saving the profile
            pass


def save_profile(
    previous: dict[str, Any], provider: str, base_url: str, secret: str
) -> dict[str, Any]:
    """Commit the profile only after a new credential has been stored."""
    preset = PRESETS.get(provider, PRESETS["custom"])
    old = previous.get("providers", {}).get(provider, {})
    profile = Profile(base_url=base_url)
    if profile.base_url == old.get("base_url"):
        profile.api_key_env = old.get("api_key_env", "")
        profile.credential_ref = old.get("credential_ref", "")
    elif profile.base_url == preset.base_url:
        profile.api_key_env = preset.api_key_env
    elif not old and not preset.base_url:
        profile.api_key_env = env_name(provider)
    if secret:
        profile.credential_ref = uuid4().hex
        _keyring().set_password(
            SERVICE, _credential_name(provider, profile.base_url, profile.credential_ref), secret,
        )
    profiles = {**previous.get("providers", {}), provider: profile.model_dump()}
    result = {**previous, "providers": profiles}
    try:
        save_document(result, previous)
    except Exception:
        if secret:
            _delete_key(provider, profile.base_url, profile.credential_ref)
        raise
    if profile.credential_ref != old.get("credential_ref"):
        _delete_key(provider, old.get("base_url", ""), old.get("credential_ref", ""))
    return result
