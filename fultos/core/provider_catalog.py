"""Discover and measure usable roles with synthetic probes to a configured provider."""

from __future__ import annotations

import base64
import io
import re
import wave
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from urllib.parse import urlsplit

import httpx
from PIL import Image

from fultos.core import providers
from fultos.core.config import ConfigError, ModelEntry, load_models
from fultos.core.logger import get_logger

log = get_logger("brain")

_NON_CHAT = re.compile(
    r"embed|rerank|moderation|guard|whisper|transcri|^tts|diffusion|speech", re.I,
)
_QUICK = re.compile(r"nano|mini|flash|instant|small|haiku|(?:^|[-_/])(?:3|7|8|9)b\b", re.I)
_IMAGE = re.compile(r"vision|llava|pixtral|[-_/]vl\b|gpt-4[.o]|gemini|cleric-v", re.I)
_REASON = re.compile(r"reason|thinking|deepseek-r1|qwen3|gpt-oss|(?:^|[-_/])o[134]\b", re.I)
_CODE = re.compile(r"coder|codestral|codegemma|codex", re.I)
_ASR = re.compile(r"whisper|transcri|speech-to-text|parakeet", re.I)
_TOOL = {"type": "function", "function": {"name": "ready",
         "description": "Report readiness", "parameters": {"type": "object", "properties": {}}}}


@dataclass(frozen=True)
class Measured:
    model_id: str
    ms: float
    tools: bool = False


@dataclass(frozen=True)
class Catalog:
    ids: list[str]
    roles: dict[str, Measured]


def _image() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (96, 96), "red").save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _text_probe(client: httpx.Client, model: str, *, vision: bool = False) -> Measured | None:
    if vision:
        content: Any = [{"type": "text", "text": "Which color fills this image? One word."},
                        {"type": "image_url", "image_url": {"url": _image()}}]
    else:
        content = "Call the ready tool if available. Otherwise reply OK."
    limit = ("max_completion_tokens" if client.base_url.host == "api.openai.com"
             and model.startswith(("gpt-5", "o1", "o3", "o4")) else "max_tokens")
    inputs = {"model": model, "messages": [{"role": "user", "content": content}], limit: 128}
    for native in ([False] if vision else [True, False]):
        started = perf_counter()
        try:
            response = client.post("chat/completions", json={**inputs, **(
                {"tools": [_TOOL]} if native else {}
            )})
            response.raise_for_status()
            result = response.json()["choices"][0]["message"]
            reply = result.get("content") or ""
            called = bool(result.get("tool_calls"))
            if (vision and "red" in reply.casefold()) or (not vision and (called or reply.strip())):
                return Measured(model, (perf_counter() - started) * 1000, called)
        except httpx.HTTPStatusError as exc:
            log.debug(f"model capability request: HTTP {exc.response.status_code}")
            if exc.response.status_code not in (400, 422) or not native:
                break
        except (httpx.RequestError, TypeError, AttributeError, KeyError, IndexError, ValueError):
            continue
    return None


def _speech_probe(client: httpx.Client, model: str) -> Measured | None:
    sample = io.BytesIO()
    with wave.open(sample, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(bytes(16000))
    started = perf_counter()
    try:
        response = client.post("audio/transcriptions", data={"model": model}, files={
            "file": ("silent-check.wav", sample.getvalue(), "audio/wav"),
        })
        response.raise_for_status()
        if isinstance(response.json().get("text"), str):
            return Measured(model, (perf_counter() - started) * 1000)
    except (httpx.HTTPError, AttributeError, ValueError):
        pass
    return None


def discover(
    base_url: str, key: str, *, transport: httpx.BaseTransport | None = None,
    configured: Sequence[ModelEntry] | None = None,
) -> Catalog:
    if configured is None:
        try:
            configured = load_models()
        except ConfigError:
            configured = []
    known = [m for m in configured if m.base_url.rstrip("/") == base_url.rstrip("/")
             and not m.is_placeholder]
    headers = {"Authorization": f"Bearer {key}"}
    if urlsplit(base_url).hostname == "api.anthropic.com":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    with httpx.Client(base_url=base_url.rstrip("/") + "/", headers=headers, timeout=8,
                      follow_redirects=False, transport=transport) as client:
        response = client.get("models")
        if known and response.status_code in (404, 405):
            payload = []
        else:
            response.raise_for_status()
            payload = response.json().get("data", [])
        rows = [row for row in payload if isinstance(row, dict) and isinstance(row.get("id"), str)]
        ids = list(dict.fromkeys([row["id"] for row in rows] + [m.model_id for m in known]))
        chat = [name for name in ids if not _NON_CHAT.search(name)]
        images = [row["id"] for row in rows if _image_capability(row)]
        candidates = {
            role: list(dict.fromkeys(m.model_id for m in known if m.task == role))
            for role in ("fast", "vision", "reasoning", "coding", "asr")
        }
        quick = sorted(chat, key=lambda name: not bool(_QUICK.search(name)))
        for role, extra in {
            "fast": quick[:2], "vision": (images or chat)[:2],
            "reasoning": [name for name in chat if _REASON.search(name)][:1],
            "coding": [name for name in chat if _CODE.search(name)][:1],
            "asr": [name for name in ids if _ASR.search(name)][:1],
        }.items():
            candidates[role].extend(name for name in extra if name not in candidates[role])
        plan = {
            role: models[:2 if role in ("fast", "vision") else 1]
            for role, models in candidates.items()
        }
        with ThreadPoolExecutor(max_workers=4) as executor:
            jobs = [(role, executor.submit(_speech_probe, client, model) if role == "asr" else
                     executor.submit(_text_probe, client, model, vision=role == "vision"))
                    for role, models in plan.items() for model in models]
            roles: dict[str, Measured] = {}
            for role, job in jobs:
                if (result := job.result()) and (role not in roles or result.ms < roles[role].ms):
                    roles[role] = result
        if "fast" in roles:
            for role in ("reasoning", "coding"):
                roles.setdefault(role, roles["fast"])
    log.info(f"provider model test: catalog={len(ids)} roles={','.join(roles) or 'none'}")
    return Catalog(ids, roles)


def _image_capability(row: dict[str, Any]) -> bool:
    architecture = row.get("architecture")
    modalities = architecture.get("input_modalities", []) if isinstance(architecture, dict) else []
    return bool("image" in (modalities or []) or row.get("supports_vision") is True
                or _IMAGE.search(row["id"]))


def save_results(provider: str, url: str, catalog: Catalog) -> None:
    document = providers.read_document()
    if document.get("providers", {}).get(provider, {}).get("base_url") != url:
        raise ValueError("Provider changed during test. Run Test again.")
    rows = [dict(row) for row in document["models"]]
    for role, result in catalog.roles.items():
        name = f"{provider}-auto-{role}"
        entry = next((row for row in rows if row.get("provider") == provider
                      and row.get("task") == role and row.get("auto_discovered")), None)
        if entry is None:
            taken = {row["name"] for row in rows}
            while name in taken:
                name += "-auto"
            entry = {"name": name, "provider": provider, "task": role, "auto_discovered": True}
            rows.append(entry)
        entry.update(model_id=result.model_id, supports_tools=result.tools,
                     supports_vision=role == "vision", probe_ms=round(result.ms, 1))
    if catalog.roles:
        providers.save_document({**document, "models": rows}, document)
