# FultosAgent

A personal Jarvis-style AI agent that runs in the background of the owner's Windows PC. Control it with Telegram text. It uses a visible cursor (`assets/cursor.svg`) for clicks, saves screenshots on the PC, and can speak task results through the PC's speakers.

- Stack: **Python 3.11+ · FastAPI · asyncio · SQLite · PySide6 overlay · python-telegram-bot · OpenAI-compatible LLM APIs (NVIDIA NIM default)**
- Architecture rule: **one feature = one file**, grouped by category folders (`fultos/tools/mouse/click.py` …).
- Safety rule: dangerous actions need owner confirmation on Telegram; kill switch always available.

## 🤖 FOR THE BUILDER AI — READ THIS FIRST
You are building this project step by step. The documents in `docs/` are the complete specification. **Do not skip, reorder, or improvise outside them.**

### Reading order
| # | File | What it defines |
|---|---|---|
| 1 | `docs/01_PRD.md` | What & why, goals, features FR-1…14, acceptance criteria, phases |
| 2 | `docs/02_DESIGN.md` | Cursor overlay, tray, Telegram UX, voice UX |
| 3 | `docs/03_ARCHITECTURE.md` | Stack, layers, process model, tool contract, input drivers |
| 4 | `docs/04_DATABASE.md` | SQLite schema + rules |
| 5 | `docs/05_API.md` | FastAPI endpoints, internal contracts, overlay protocol |
| 6 | `docs/06_AGENT.md` | Agent loop, prompts, model routing, memory, guards |
| 7 | `docs/07_FILE_TREE.md` | EXACT file/folder paths (source of truth) |
| 8 | `docs/08_SETUP.md` | Install, env, `models.json`, settings, requirements |
| 9 | `docs/09_PROJECT_IMPLEMENTATION.md` | **Ordered task list (T0.1 → T4.4)** — your work order |
| 10 | `docs/10_FEATURE_DEVELOPMENT.md` | Recipe + template to add/modify a tool |
| 11 | `docs/11_AUTH_AND_SECURITY.md` | Auth, risk levels, gate, blocklist, injection defense |
| 12 | `docs/12_MCP_CONNECTION.md` | MCP client/server |
| 13 | `docs/13_INTEGRATIONS.md` | LLM, Telegram, STT/TTS, OCR, Windows APIs |
| 14 | `docs/14_TESTING_QA.md` | Tests, fakes, scenarios, QA checklist |
| 15 | `docs/15_DEBUGGING.md` | Logs, tools, symptom→file map |

### Golden rules
1. Work **one task at a time** from `09_PROJECT_IMPLEMENTATION.md`, in order. Tick the box, add a line to `docs/CHANGELOG.md`.
2. Create files **only** at paths listed in `07_FILE_TREE.md`. If you need a new path, add it to the tree first.
3. Every tool follows the contract in `03_ARCHITECTURE.md §8` and the template in `10_FEATURE_DEVELOPMENT.md §2`. One tool per file; tool name = `folder.file`.
4. Dependencies point downward only (`03 §3`). Tools never import other tools or the brain.
5. No hard-coded secrets/model ids/paths. Keys come from `.env` (owner fills them). Models come from `models.json`.
6. Every tool: typed params, timeout, errors returned (not raised), overlay cursor used for on-screen actions, unit test, correct risk level.
7. ≤ ~200 lines per file. Split instead of growing.
8. Security is not optional: nothing runs without `security.gate`. Follow `11_AUTH_AND_SECURITY.md` exactly.
9. Never delete or weaken tests to make them pass. Never "improve" unrelated files.
10. Ambiguity → pick the simplest option consistent with the docs, record it in `docs/DECISIONS.md`, continue. Ask the owner only for security-relevant or missing-credential questions.
11. After each phase run the full tests and the phase acceptance checks.
12. If a doc contradicts another: `01_PRD` > `03_ARCHITECTURE` > `07_FILE_TREE` > rest. Note the conflict in `DECISIONS.md`.

### Start here
1. Read docs 01–08.
2. Execute **Phase 0** in `09_PROJECT_IMPLEMENTATION.md`.
3. Report progress after each task: `T<id> done — files — tests — next`.

## Quick start (owner)
```powershell
py -3.11 -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env     # add bot token, owner id, API keys
python main.py --check
python main.py
```
Put your cursor image at `assets/cursor.svg`.

Use **+** in the desktop status pill to open Settings. On **Models**, add your providers
and use **Test all** to load working models for Fast, Vision and the other roles.
Set a role to **Automatic** to use its fastest verified model across providers.
Keys entered in Settings are stored in Windows Credential Manager.

Drag the grip on the left to move the status pill. The pill remembers its position.
**−** keeps the task title, Settings and the restore button visible. **Stop** cancels work
and shuts down FultosAgent. The connection chip shows response latency to the Fast model's API.

Website links and searches open in Microsoft Edge. Music requests use YouTube in Edge.
Say **song chalao** to play a result, **dusra song bajao** to play a recommendation
in the existing YouTube tab, or **stop song** to pause it. A named song searches for
the title. **YouTube par neeche scroll karo** scrolls the page and checks movement.

## Link and microphone

Link starts off. On your home Wi-Fi or personal hotspot, enable it in **Settings → Link**,
then click **Show QR to connect phone**. In the phone app, open **Home → Scan & Connect**.
For manual pairing, enter the displayed PC address, port and key in the phone app.
The **Voice** page configures transcription and the PC push-to-talk input.
Use **Spoken language** and **Voice** to choose how progress is spoken on the PC.
Speech uses installed Windows voices. **Announce actions** controls progress announcements.
On a PC without an input device, the pill shows **No mic** and phone voice still works.
Use `/link status`, `/link regen`, and `/link off` from your Telegram chat.
See [Phone testing](docs/PHONE_TEST.md) for connection and mock-phone steps.
For Android client maintenance, see the [AI Studio prompt](docs/MIC_APP_UPDATE_PROMPT.md).

## Folder map (short)
`fultos/tools/<category>/<feature>.py` — capabilities • `fultos/brain/` — agent loop & prompts • `fultos/security/` — gate, risk, audit • `fultos/drivers/` — OS access • `fultos/cursor/` — overlay • `fultos/channels/` — Telegram/voice • `fultos/api/` — FastAPI • `fultos/storage/` — SQLite • `tests/` • `docs/`

## Status
v0.7.0 includes LAN phone voice, pairing QR, verified desktop workflows, multi-provider
model testing and the movable status pill. The roadmap is in `docs/09_PROJECT_IMPLEMENTATION.md`.
