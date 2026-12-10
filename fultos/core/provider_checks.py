"""Use the same credentials and discovery flow from Settings and the CLI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from fultos.core import provider_catalog, providers
from fultos.core.config import ConfigError, load_models, require_env, require_model_key


@dataclass(frozen=True)
class Check:
    name: str
    profile: providers.Profile
    catalog: provider_catalog.Catalog | None = None
    issue: str = ""
    api_key_env: str = ""


def profile_for(name: str, document: dict[str, Any], url: str = "") -> providers.Profile:
    saved = document.get("providers", {}).get(name, {})
    preset = providers.PRESETS.get(name, providers.PRESETS["custom"])
    url = providers.Profile(base_url=url or saved.get("base_url") or preset.base_url).base_url
    if url == saved.get("base_url"):
        return providers.Profile.model_validate(saved)
    env = preset.api_key_env if url == preset.base_url else ""
    if not preset.base_url and not saved:
        env = providers.env_name(name)
    return providers.Profile(base_url=url, api_key_env=env)


def configured_names(document: dict[str, Any]) -> list[str]:
    names = list(document.get("providers", {}))
    models = (m for m in load_models() if not m.provider and not m.is_placeholder)
    urls = {m.base_url.rstrip("/") for m in models}
    return names + [name for name, preset in providers.PRESETS.items()
                    if name not in names and preset.base_url in urls]


def key_for(name: str, profile: providers.Profile) -> str:
    value, _ = _credential(name, profile)
    return value


def _credential(name: str, profile: providers.Profile) -> tuple[str, str]:
    if profile.credential_ref:
        key = providers.get_key(name, profile.base_url, profile.credential_ref)
        if key:
            return key, profile.api_key_env
    if profile.api_key_env:
        try:
            return require_env(profile.api_key_env), profile.api_key_env
        except ConfigError:
            pass
    for entry in load_models():
        if not entry.provider and entry.base_url.rstrip("/") == profile.base_url:
            try:
                return require_model_key(entry), entry.api_key_env
            except ConfigError:
                continue
    raise ConfigError("Add an API key for this provider.")


def probe(name: str, profile: providers.Profile) -> Check:
    try:
        key, key_env = _credential(name, profile)
        catalog = provider_catalog.discover(profile.base_url, key)
        return Check(name, profile, catalog, api_key_env=key_env)
    except ConfigError:
        issue = "Add an API key for this provider."
    except httpx.HTTPStatusError as exc:
        issue = f"Model listing returned HTTP {exc.response.status_code}."
    except Exception as exc:  # noqa: BLE001 — a remote response may include secrets
        issue = f"{type(exc).__name__}. Check the provider URL and key."
    return Check(name, profile, issue=issue)


def save(check: Check) -> None:
    if not check.catalog or not check.catalog.roles:
        return
    current = providers.read_document()
    if profile_for(check.name, current, check.profile.base_url) != check.profile:
        raise ValueError("Provider changed during the test.")
    profiles = current.get("providers", {})
    profile = check.profile.model_copy(update={"api_key_env": check.api_key_env}).model_dump()
    if profiles.get(check.name) != profile:
        providers.save_document({**current, "providers": {**profiles, check.name: profile}},
                                current)
    provider_catalog.save_results(check.name, check.profile.base_url, check.catalog)


def apply_checks(checks: list[Check]) -> tuple[str, bool]:
    messages: list[str] = []
    verified = False
    for check in checks:
        save(check)
        roles = ", ".join(check.catalog.roles) if check.catalog else ""
        verified |= bool(roles)
        messages.append(f"{check.name} · {roles or check.issue or 'No verified roles'}")
    return "\n".join(messages), verified


def set_route(role: str, selected: str | None) -> None:
    current = providers.read_document()
    routes = dict(current.get("routes", {}))
    if selected:
        routes[role] = selected
    else:
        routes.pop(role, None)
    providers.save_document({**current, "routes": routes}, current)
