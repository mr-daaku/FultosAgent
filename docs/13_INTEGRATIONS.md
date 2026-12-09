# 13 — INTEGRATIONS

All external services sit behind small wrappers in `fultos/integrations/`. Core code never imports vendor SDKs directly except inside these files. Swapping a provider = editing one file + `models.json`.

## 1. LLM providers (OpenAI-compatible) — `openai_compat.py`, `nvidia_nim.py`
- Client: `openai.AsyncOpenAI(base_url=..., api_key=os.environ[api_key_env])`.
- Default provider: NVIDIA NIM at `https://integrate.api.nvidia.com/v1` (key from build.nvidia.com). Any OpenAI-compatible endpoint works (OpenRouter, Groq, local Ollama/LM Studio `http://localhost:11434/v1`, etc.).
- Owner can use a **different model + different key per role** (fast, reasoning, coding, vision, embedding, asr, tts) — that's why `models.json` has `task` + `api_key_env` per entry.
- Features required in wrapper: timeout (default 60 s), 2 retries with jittered backoff on 429/5xx, streaming, tool-call parsing, fallback chain (`fallbacks`), token usage capture into `tasks.tokens_in/out`, `supports_tools=false` models get a ReAct-style JSON fallback prompt.
- Vision: send images as `image_url` with `data:image/jpeg;base64,…` (downscaled, JPEG q=80) unless provider needs another format.
- Health check on startup (`--check`): 1-token ping per configured model, report in `/status`.

`models.json` schema (validated by `core/config.py`):
```
name, model_id, task, base_url, api_key_env, supports_tools, supports_vision,
max_tokens, temperature, timeout_s, fallbacks[], extra_body{}
```
Owner chooses actual model ids (e.g. fast = a small/flash model, reasoning = a thinking model, vision = a VLM). The builder AI must NOT assume specific ids; read them from the file.

## 2. Telegram — `channels/telegram/*`, `integrations/telegram_files.py`
- `python-telegram-bot` v21+, `Application.run_polling` inside the main asyncio loop (use `app.initialize/start/updater.start_polling` manually to share the loop).
- Features: text, photos (→ vision), documents (saved to `data/inbox/`), voice notes (Phase 3 → STT), inline keyboards, message edit for progress, chat actions (`typing`, `upload_photo`), reactions.
- Limits: 4096 chars/message → chunk; 50 MB bot upload cap → large files: send path/notice instead; edit rate ≤ 1/1.2 s.
- Bot commands registered with `set_my_commands` at startup.
- Error handler: log + never crash polling; handle `Conflict` (409) by backing off and warning.

## 3. Speech-to-text (Phase 3) — `whisper_local.py`, NIM ASR via `openai_compat`

Link and PC mic STT follow doc 18. Use PCM16 at 16 kHz, an optional cached
faster-whisper CPU model, or the configured ASR model's audio transcriptions
endpoint. The Link listener carries JPEG and PCM on separate binary kinds.
- Local: `faster-whisper` (model size configurable `tiny|base|small`; `int8` on CPU). Language auto-detect incl. Hindi/English.
- Remote: ASR model entry from `models.json` (`task: asr`).
- Interface (`channels/voice/stt.py`): `async def transcribe(audio: bytes|Path, lang: str|None) -> str`.
- Telegram voice notes are OGG/Opus → convert to 16 kHz mono WAV with `ffmpeg` (bundle `ffmpeg.exe` in `bin/` or document install) .

## 4. Text-to-speech (Phase 3) — `edge_tts_provider.py`, NIM TTS
- Default: `edge-tts` (free, good Hindi/English voices, e.g. `hi-IN-MadhurNeural`, `en-IN-NeerjaNeural`).
- Interface (`channels/voice/tts.py`): `async def speak(text, voice=None) -> Path` + `play(Path)` via `sounddevice`/`winsound`.
- Interruptible; skip code blocks and URLs when speaking.

## 5. Wake word & mic (Phase 3)
`openwakeword` (local) for "hey fultos" (train/choose a stock phrase initially); VAD via `webrtcvad` or silero. `sounddevice` for capture. All inside `channels/voice/`.

## 6. OCR & vision helpers
- OCR: `rapidocr-onnxruntime` in `drivers/screen/ocr_engine.py` (CPU, offline). Fallback `pytesseract` if installed.
- Image matching: OpenCV template matching (`find_image`), optional.
- Screen diff: perceptual hash/`numpy` diff in `drivers/screen/diff.py`.

## 7. Windows APIs
`pywin32` (win32gui, win32api, win32process, win32con), `pywinauto` (UIA backend), `psutil`, `pycaw` (volume), `screen-brightness-control`, `send2trash`, `pystray`, `winrt`/`win10toast` or `plyer` for toasts. All imports isolated under `drivers/` and `tools/system/`.

## 8. Web helpers (`tools/browser/`)
- `open_url`: `webbrowser`/`os.startfile`.
- `web_search`: provider interface (DuckDuckGo HTML via `httpx` default; optional Brave/Tavily/SerpAPI key env). Results returned as untrusted data.
- `download_file`: `httpx` streaming to `data/downloads/` with size cap, hash, no auto-execute.

## 9. Optional future integrations (do not build now)
Google Calendar/Gmail/Drive (via MCP), Home Assistant, GitHub, WhatsApp, Discord, Android phone control (adb), Spotify. Each = new file in `integrations/` or an MCP server.

## 10. Rules
- Every integration: timeout, retry policy, clear error messages, redaction of secrets in logs.
- Integration availability reported in `/status`; missing optional integration disables the feature, doesn't crash.
- No telemetry. No analytics SDKs.
