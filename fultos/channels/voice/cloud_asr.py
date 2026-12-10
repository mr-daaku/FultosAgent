"""OpenAI-compatible speech recognition using one reusable connection pool."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from fultos.core.config import ModelEntry

PROMPT = ("Hinglish Hindi-English desktop commands. Common names: Notepad, YouTube, "
          "Edge, Chrome, Telegram. Example: Notepad kholo.")


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    backend: str
    model: str = ""


async def transcribe(
    model: ModelEntry, key: str, wav: bytes, language: str, *, client: httpx.AsyncClient,
) -> Transcript:
    data = {"model": model.model_id, "prompt": PROMPT, "response_format": "json"}
    if language != "auto":
        data["language"] = language
    response = await client.post(
        model.base_url.rstrip("/") + "/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"}, data=data,
        files={"file": ("speech.wav", wav, "audio/wav")},
        timeout=min(model.timeout_s, 15),
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise ValueError("Audio provider returned an invalid response.")
    lang = result.get("language") or language
    return Transcript(result["text"].strip(), lang if isinstance(lang, str) else language,
                      "cloud", model.model_id)
