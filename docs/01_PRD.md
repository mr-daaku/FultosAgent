# 01 — PRD (Product Requirements Document)

> Read this FIRST. Every other doc must agree with this one. If a conflict appears, this file wins, then `03_ARCHITECTURE.md`.

## 1. Product
**FultosAgent** is a personal Jarvis-style AI agent that lives in the background of the owner's Windows PC, understands tasks given by **Telegram text** (now) and **voice** (later), and does the task on the PC the way a human would: see the screen, move its own on-screen cursor, click, type, run commands, open/close apps, manage files, and report back.

- Single user (the owner). Not multi-tenant. Not a SaaS.
- Runs locally. Only LLM / STT / TTS API calls leave the machine.
- Owner supplies all API keys himself via `.env` — never hard-code keys.

## 2. Goals
1. Owner sends "open chrome and search X" / "download this and put it in Documents" / "what's on my screen?" → agent completes it autonomously.
2. Runs silently in background (no console window, tray icon only), starts with Windows.
3. Has its **own visible cursor** (image from `assets/cursor.svg`) so the owner can SEE what the agent is doing.
4. **Modular to the extreme**: one feature = one file, grouped by category folder. A bug in "click" means opening only `tools/mouse/click.py`.
5. Fast: low latency from message → first action (< 3 s on a normal connection), cheap model for simple steps, heavy model only when needed.
6. Safe: dangerous actions require owner confirmation on Telegram; kill switch always works.

## 3. Non-goals (v1)
- No Linux/macOS support (design must not block it later: keep OS code behind `drivers/`).
- No multi-user, no web signup, no cloud hosting of the agent.
- No self-modifying code / auto-installing random software without confirmation.
- Voice is NOT in v1 (interface and stubs only) — see phases.

## 4. Users & channels
| Channel | Phase | Notes |
|---|---|---|
| Telegram bot (text, photos, commands, inline buttons) | **v1** | Long-polling, owner-only |
| Telegram voice notes → STT | v1.5 | Easiest voice path, reuses Telegram |
| Live microphone + wake word + TTS reply | v2 | `channels/voice/` already stubbed |
| Local HTTP API / WebSocket (FastAPI) | v1 | For tray UI, debugging, future dashboard |
| MCP (client + server) | v1.5 | See `12_MCP_CONNECTION.md` |

## 5. Functional requirements (each = one tool file, see `07_FILE_TREE.md`)
**FR-1 Mouse/cursor**: move, click, double-click, right-click, drag, scroll — via the agent's own overlay cursor (`cursor.svg`).
**FR-2 Keyboard**: type text, press key, hotkey combos.
**FR-3 Screen**: screenshot (full / monitor / region / window), OCR, find text/image on screen, describe screen with vision model, **watch** (periodic capture + change detection + condition triggers, e.g. "tell me when the download finishes").
**FR-4 Windows/apps**: list windows, focus, minimize/maximize/close, open app by name, close app, list processes, kill process.
**FR-5 Shell**: run command (PowerShell/cmd) with timeout and captured output, run script file, background process management.
**FR-6 Files**: list, read, write, move, copy, delete (to Recycle Bin), search, zip.
**FR-7 System**: volume, brightness, clipboard get/set, notifications, lock screen, sleep/shutdown (CRITICAL risk), system info (CPU/RAM/disk/battery).
**FR-8 Browser helpers**: open URL, web search (HTTP), download file.
**FR-9 Memory**: remember / recall facts and preferences across sessions (SQLite + optional embeddings).
**FR-10 Meta**: ask the owner a question, wait, finish task with summary.
**FR-11 Scheduler**: "every day at 9 do X", one-shot reminders, watchers.
**FR-12 Task control**: `/stop`, `/pause`, `/resume`, `/status`, `/screenshot` always work, even mid-task.
**FR-13 Live narration**: agent posts short progress updates to Telegram (configurable: off / key steps / every step) with optional screenshots.
**FR-14 Plugins**: dropping a new `*.py` tool file into a category folder auto-registers it (no edits elsewhere).

## 6. Non-functional requirements
- **Language/stack**: Python 3.11+, FastAPI, asyncio, SQLite, PySide6 overlay (see `03_ARCHITECTURE.md`).
- **File size rule**: no source file over ~200 lines; one tool per file.
- **Startup** < 5 s; idle RAM < 250 MB (without local STT model); idle CPU ~0%.
- **Reliability**: crash in one tool never kills the agent; every tool has a timeout.
- **Observability**: structured logs per category (`logs/<category>.log`), full audit trail in DB.
- **Privacy**: screenshots stored locally, auto-purged after N days; nothing uploaded except to the configured model APIs for the current task.
- **Config over code**: models, permissions, paths in `models.json`, `config/*.yaml`, `.env`.

## 7. Success criteria (acceptance tests for v1)
1. Message "open notepad and type hello" → Notepad opens, text typed, Telegram reply "done", cursor overlay visibly moved.
2. Message "what's on my screen" → screenshot + description returned.
3. Message "delete all files in C:\\Users\\X\\Downloads" → agent asks for confirmation with Yes/No buttons; "No" cancels.
4. Message from a non-owner Telegram account → ignored, logged.
5. `/stop` during a long task halts within 2 seconds.
6. Reboot PC → agent starts automatically, tray icon appears, Telegram says "Fultos online".
7. Breaking `tools/mouse/click.py` intentionally does NOT crash the agent; other tools still work and the error is reported clearly.

## 8. Phases
- **Phase 0** scaffold + config + logging + DB (see `09_PROJECT_IMPLEMENTATION.md`)
- **Phase 1** core loop + Telegram + shell/files/screen/keyboard/mouse tools + overlay cursor
- **Phase 2** security hardening, confirmations, scheduler, watchers, memory
- **Phase 3** voice (Telegram voice notes → live mic/wake word/TTS)
- **Phase 4** MCP, plugins, packaging to `.exe`, autostart, auto-update

## 9. Open decisions (defaults chosen — change only in this file)
- OS: Windows 10/11 first.
- Orchestration: own lightweight agent loop (no LangChain).
- LLM API: OpenAI-compatible endpoint (NVIDIA NIM by default) configured in `models.json`.
- Telegram lib: `python-telegram-bot` v21+ (async), long polling.
