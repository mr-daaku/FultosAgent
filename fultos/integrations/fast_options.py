"""Provider-specific generation switches for latency-sensitive requests."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from fultos.core.config import ModelEntry


def neutral_reasoning(entry: ModelEntry) -> dict[str, Any]:
    host = urlsplit(entry.base_url).hostname
    model = entry.model_id.casefold()
    if host == "integrate.api.nvidia.com" and "nemotron" in model and "reasoning" in model:
        return {"chat_template_kwargs": {"enable_thinking": False}}
    if host == "openrouter.ai":
        return {"reasoning": {"enabled": False}}
    if host == "api.openai.com" and model.startswith(("gpt-5.1", "gpt-5.2", "gpt-5.4")):
        return {"reasoning_effort": "none"}
    return {}
