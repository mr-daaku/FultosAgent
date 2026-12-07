"""Configuration loader — layering per 03_ARCHITECTURE §11:

    config/settings.yaml  ->  config/permissions.yaml  ->  .env  ->  environment variables

Later layers override earlier ones. Secrets are NEVER part of Settings; they are read
via `require_env()` / `fultos.security.secrets` (T1.2) and never logged or stored in DB.
"""

from __future__ import annotations

import os
from json import JSONDecodeError
from pathlib import Path
from typing import Any, ClassVar, Literal

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ValidationError
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from fultos.core import providers
from fultos.utils import paths


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid — message tells the user what to fix."""


# --- settings.yaml sections (config/settings.yaml) ---------------------------

class AgentCfg(BaseModel):
    max_steps: int = 40
    max_task_seconds: int = 600
    max_parallel_tasks: int = 1
    progress_mode: Literal["off", "key_steps", "every_step"] = "key_steps"
    quiet_hours: str = ""


class CursorCfg(BaseModel):
    enabled: bool = True
    svg_path: str = "assets/cursor.svg"
    size_px: int = 48
    hotspot: tuple[int, int] = (24, 14)
    keep_visible: bool = True
    speed: Literal["fast", "normal", "human"] = "normal"
    show_label: bool = True


class InputCfg(BaseModel):
    mode: Literal["auto", "uia", "postmsg", "real"] = "auto"
    pause_when_user_active: bool = True
    restore_cursor_position: bool = True


class ScreenCfg(BaseModel):
    share_with_models: bool = False
    max_image_edge: int = 1280
    capture_format: Literal["png", "jpg"] = "png"


class StorageCfg(BaseModel):
    screenshot_retention_days: int = 7
    db_path: str = "data/fultos.db"


class SecurityCfg(BaseModel):
    mode: Literal["strict", "normal", "trusted"] = "normal"
    confirm_timeout_s: int = 120
    kill_hotkey: str = "ctrl+alt+shift+k"


class ChannelCfg(BaseModel):
    enabled: bool = False


class ChannelsCfg(BaseModel):
    telegram: ChannelCfg = ChannelCfg()
    voice: ChannelCfg = ChannelCfg()


class ApiCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765


# --- settings source: YAML below .env/env -----------------------------------


class Settings(BaseSettings):
    """Validated app settings. Env vars and `.env` override YAML values."""

    yaml_path: ClassVar[Path] = paths.SETTINGS_FILE

    model_config = SettingsConfigDict(
        env_file=paths.ENV_FILE,
        env_nested_delimiter="__",
        extra="ignore",
        validate_default=True,
    )

    agent: AgentCfg
    security: SecurityCfg
    cursor: CursorCfg = CursorCfg()
    input: InputCfg = InputCfg()
    screen: ScreenCfg = ScreenCfg()
    storage: StorageCfg = StorageCfg()
    channels: ChannelsCfg = ChannelsCfg()
    api: ApiCfg = ApiCfg()
    log_level: str = "INFO"

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ) -> tuple[Any, ...]:
        # Priority (high -> low): OS env (FULTOS_-prefixed only, so ambient names like
        # AGENT/API can never collide with sections) > .env (unprefixed: LOG_LEVEL,
        # 08 §4) > settings.yaml > init kwargs.
        scoped_env = EnvSettingsSource(settings_cls, env_prefix="FULTOS_")
        yaml_source = YamlConfigSettingsSource(settings_cls, yaml_file=settings_cls.yaml_path)
        return (scoped_env, dotenv_settings, yaml_source, init_settings)


def load_settings(settings_file: Path | None = None) -> Settings:
    """Load and validate settings. Raises ConfigError with a clear, actionable message."""
    path = settings_file or paths.SETTINGS_FILE
    if not path.is_file():
        raise ConfigError(f"settings file not found: {path} (restore config/settings.yaml)")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a YAML mapping, got {type(raw).__name__}")
    Settings.yaml_path = path
    try:
        # yaml/env sources fill the required sections; mypy can't see custom sources
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigError(f"invalid config in {path} — {problems}") from exc


def require_env(name: str) -> str:
    """Return a required credential from env/.env; ConfigError names the key to add."""
    value = os.environ.get(name) or (
        dotenv_values(paths.ENV_FILE).get(name) if paths.ENV_FILE.is_file() else None)
    if not value:
        raise ConfigError(f"Missing key '{name}' — add it to .env (see .env.example)")
    return value


# --- models.json (13 §1: owner picks the actual model ids, never the builder) -


class ModelEntry(BaseModel):
    """One models.json entry: a model bound to one role/task."""

    name: str
    model_id: str
    task: Literal["fast", "reasoning", "coding", "vision", "embedding", "asr", "tts"]
    base_url: str
    api_key_env: str
    provider: str | None = None
    credential_ref: str = ""
    supports_tools: bool = True
    supports_vision: bool = False
    max_tokens: int = 2048
    temperature: float = 0.2
    timeout_s: float = 60.0
    fallbacks: list[str] = []
    extra_body: dict[str, Any] = {}

    @property
    def is_placeholder(self) -> bool:
        return "<" in self.model_id or not self.model_id.strip()


def parse_models(document: dict[str, Any]) -> list[ModelEntry]:
    entries, routes = providers.resolve_entries(document)
    models = [ModelEntry.model_validate(entry) for entry in entries]
    if len({entry.name for entry in models}) != len(models):
        raise ValueError("Give each model entry a unique name.")
    return sorted(models, key=lambda entry: entry.name != routes.get(entry.task))


def load_models(path: Path | None = None) -> list[ModelEntry]:
    """Load model routes, including older entries that specify their endpoint directly."""
    p = path or paths.MODELS_FILE
    try:
        return parse_models(providers.read_document(p))
    except FileNotFoundError as exc:
        raise ConfigError(f"models file not found: {p} (restore models.json)") from exc
    except JSONDecodeError as exc:
        raise ConfigError(f"{p.name} is not valid JSON: {exc}") from exc
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Cannot load {p.name}: {exc}") from exc


def require_model_key(entry: ModelEntry) -> str:
    if entry.provider and entry.credential_ref:
        from fultos.security.secrets import remember_secret

        key = providers.get_key(entry.provider, entry.base_url, entry.credential_ref)
        if key:
            remember_secret(key)
            return key
    if entry.api_key_env:
        return require_env(entry.api_key_env)
    raise ConfigError(f"Set an API key for '{entry.provider or entry.name}' in model settings.")


def models_by_role(models: list[ModelEntry]) -> dict[str, list[ModelEntry]]:
    grouped: dict[str, list[ModelEntry]] = {}
    for entry in models:
        grouped.setdefault(entry.task, []).append(entry)
    return grouped
