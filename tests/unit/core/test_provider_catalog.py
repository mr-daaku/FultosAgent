import json
from pathlib import Path

import httpx
import pytest

from fultos.brain.model_router import ModelRouter
from fultos.core import provider_catalog, provider_checks, providers
from fultos.core.config import ConfigError, ModelEntry, load_models, require_env, require_model_key


def test_probe_imports_only_working_roles() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [
                {"id": "quick-mini"}, {"id": "test-vision", "supports_vision": True},
                {"id": "unsafe-to-pick-embedding"},
            ]})
        sent = json.loads(request.content)
        content = sent["messages"][0]["content"]
        if sent["model"] == "test-vision" and isinstance(content, list):
            assert content[1]["image_url"]["url"].startswith("data:image/")
            answer = "Red"
        elif sent["model"] == "test-vision" or isinstance(content, list):
            return httpx.Response(400)
        else:
            assert sent["model"] == "quick-mini"
            answer = "OK"
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    result = provider_catalog.discover("https://example.invalid/v1", "fixture-key",
                                       transport=httpx.MockTransport(handle))
    assert {role: model.model_id for role, model in result.roles.items()} == {
        "fast": "quick-mini", "vision": "test-vision", "coding": "quick-mini",
        "reasoning": "quick-mini",
    }


def test_auto_routes_choose_fastest_across_providers_and_keep_manual_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "models.json"
    monkeypatch.setattr(providers.paths, "MODELS_FILE", path)
    a, b = "https://a.invalid/v1", "https://b.invalid/v1"
    path.write_text(json.dumps({"providers": {"first": {"base_url": a},
                                             "second": {"base_url": b}}, "models": [
        {"name": "manual", "task": "fast", "model_id": "x", "provider": "first"},
    ]}), encoding="utf-8")
    for provider, url, ms in (("first", a, 420.0), ("second", b, 85.0)):
        provider_catalog.save_results(provider, url, provider_catalog.Catalog(
            ["ready"], {"fast": provider_catalog.Measured("ready", ms)},
        ))
    router = ModelRouter(load_models())
    fast = router.pick("hi", 0)
    assert fast and fast.provider == "second"
    assert router.fallback_chain(fast)[0].provider == "first"
    previous = providers.read_document()
    providers.save_document({**previous, "routes": {"fast": "manual"}}, previous)
    assert ModelRouter(load_models()).pick("hi", 0).name == "manual"


def test_prefers_generic_model_credential_and_accepts_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("NVIDIA_API_KEY_FAST", "old-example")
    monkeypatch.setenv("MODELS_API_KEY_FAST", "new-example")
    assert require_env("NVIDIA_API_KEY_FAST") == "new-example"
    assert "MODELS_API_KEY" not in providers.credential_names("MODELS_GROQ_API_KEY")


def test_discovery_prioritizes_configured_fast_and_vision_when_catalog_is_missing() -> None:
    url = "https://custom.invalid/v1"
    entries = [
        ModelEntry(name=role, model_id=f"private/{role}", task=role,
                   api_key_env="MODELS_API_KEY", base_url=url)
        for role in ("fast", "vision")
    ]

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(404)
        sent = json.loads(request.content)
        assert sent["max_tokens"] >= 96
        multimodal = isinstance(sent["messages"][0]["content"], list)
        if multimodal != (sent["model"] == "private/vision"):
            return httpx.Response(400)
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "red" if sent["model"] == "private/vision" else "OK",
        }}]})

    catalog = provider_catalog.discover(url, "test", configured=entries,
                                        transport=httpx.MockTransport(handle))
    assert catalog.roles["fast"].model_id == "private/fast"
    assert catalog.roles["vision"].model_id == "private/vision"


def test_preset_key_is_not_reused_on_another_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODELS_OPENAI_API_KEY", "preset-test-key")
    monkeypatch.setattr(provider_checks, "load_models", lambda: [])
    default = provider_checks.profile_for("openai", {})
    assert provider_checks.key_for("openai", default) == "preset-test-key"
    other = provider_checks.profile_for("openai", {}, "https://other.invalid/v1")
    with pytest.raises(ConfigError, match="Add an API key"):
        provider_checks.key_for("openai", other)


def test_import_persists_the_legacy_env_used_for_the_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "models.json"
    monkeypatch.setattr(providers.paths, "MODELS_FILE", path)
    monkeypatch.setattr(providers.paths, "ENV_FILE", tmp_path / ".env")
    key_name = "MODELS_TEST_LEGACY_KEY"
    monkeypatch.setenv(key_name, "fixture-provider-key")
    endpoint = providers.PRESETS["nvidia"].base_url
    path.write_text(json.dumps({"models": [{
        "name": "manual", "model_id": "test/model", "task": "fast",
        "base_url": endpoint, "api_key_env": key_name,
    }]}), encoding="utf-8")

    def discover(url: str, key: str) -> provider_catalog.Catalog:
        assert url == endpoint and key == "fixture-provider-key"
        return provider_catalog.Catalog(
            ["test/model"], {"fast": provider_catalog.Measured("test/model", 150)},
        )

    monkeypatch.setattr(provider_catalog, "discover", discover)
    document = providers.read_document()
    profile = provider_checks.profile_for("nvidia", document)
    monkeypatch.setattr(provider_checks, "require_env", lambda _name: _missing())
    check = provider_checks.probe("nvidia", profile)
    provider_checks.save(check)
    imported = next(model for model in load_models() if model.provider == "nvidia")
    assert imported.api_key_env == key_name
    assert require_model_key(imported) == "fixture-provider-key"


def _missing() -> str:
    raise ConfigError("No provider-specific key.")
