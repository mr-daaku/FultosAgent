"""Decode short commands with one shared Whisper encoder pass."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from faster_whisper import WhisperModel

MAX_COMMAND_SAMPLES = 8 * 16000
MIN_ENCODER_FRAMES = 512
SILENCE_FRAMES = 50
MAX_COMMAND_TOKENS = 128
HOTWORDS = "Notepad, YouTube, Edge, Chrome, Telegram, Downloads, Settings, Calculator"


def decode_command(
    model: WhisperModel, samples: np.ndarray, language: str,
) -> tuple[str, str] | None:
    """Return None to use standard decoding for longer or uncertain audio."""
    if samples.size > MAX_COMMAND_SAMPLES:
        return None
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.transcribe import get_compression_ratio
    from faster_whisper.vad import get_speech_timestamps

    spans = get_speech_timestamps(samples)
    if not spans:
        return "", language
    speech = samples[spans[0]["start"]:spans[-1]["end"]]
    features = model.feature_extractor(speech)
    frames = max(MIN_ENCODER_FRAMES, features.shape[-1] + SILENCE_FRAMES)
    encoded = model.encode(pad_or_trim(features, length=frames))
    if not model.model.is_multilingual:
        language = "en"
    elif language == "auto":
        token, confidence = model.model.detect_language(encoded)[0][0]
        if confidence < 0.45:
            return None
        language = token[2:-2]
    tokenizer = Tokenizer(model.hf_tokenizer, model.model.is_multilingual,
                          task="transcribe", language=language)
    prefix = model.get_prompt(tokenizer, [], without_timestamps=True, hotwords=HOTWORDS)
    result = model.model.generate(
        encoded, [prefix], beam_size=1, max_length=MAX_COMMAND_TOKENS, return_scores=True,
        return_no_speech_prob=True, no_repeat_ngram_size=3, repetition_penalty=1.08,
    )[0]
    tokens = result.sequences_ids[0]
    if len(prefix) + len(tokens) >= MAX_COMMAND_TOKENS:
        return None
    score = result.scores[0] * len(tokens) / (len(tokens) + 1)
    text = tokenizer.decode(tokens).strip()
    if not text or score < -1.0 or result.no_speech_prob > 0.6:
        return None
    return (text, language) if get_compression_ratio(text) <= 2.4 else None
