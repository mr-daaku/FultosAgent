# 08 — SETUP

Target: Windows 10/11, Python 3.11 or 3.12 (64-bit). Run PowerShell as normal user (admin only if the owner wants to control elevated windows).

## 1. Prerequisites
- Python 3.11+ (`py --version`), Git, VS Code (optional).
- A Telegram bot token (BotFather) and the owner's numeric Telegram user id.
- An API key for the LLM provider (NVIDIA NIM: build.nvidia.com → get API key).

## 2. Telegram bot
1. Open `@BotFather` → `/newbot` → name + username → copy token → `TELEGRAM_BOT_TOKEN`.
2. Get owner id: message `@userinfobot` → copy numeric id → `OWNER_TELEGRAM_ID`.
3. In BotFather: `/setprivacy` → Enable (bot ignores groups), `/setjoingroups` → Disable.

## 3. Install
```powershell
cd FultosAgent
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements.txt
copy .env.example .env     # then edit .env
```

## 4. `.env.example`
```
# Telegram
TELEGRAM_BOT_TOKEN=
OWNER_TELEGRAM_ID=

# Local API
FULTOS_API_TOKEN=            <generate-a-unique-local-token>
FULTOS_API_PORT=8765

# Model provider keys (names referenced by models.json → api_key_env)
MODELS_API_KEY=
MODELS_API_KEY_FAST=
MODELS_API_KEY_REASONING=
MODELS_API_KEY_VISION=
MODELS_API_KEY_CODING=
MODELS_API_KEY_ASR=
MODELS_API_KEY_TTS=
MODELS_GROQ_API_KEY=
MODELS_OPENROUTER_API_KEY=
MODELS_OPENAI_API_KEY=

# Optional
LOG_LEVEL=INFO
```
Keys are added by the OWNER himself. The builder AI must never invent or hard-code keys.

## 5. `models.json` (example shape — owner fills ids/keys)

Open **+ → Models**. Choose a preset or use **Add provider**, then enter its base URL and
key. **Test** checks the selected provider. **Test all** checks every configured provider.
Working models are added to the role pickers. **Automatic** chooses the fastest verified route
across providers and uses the other configured models as fallbacks. Selecting a specific model
pins that role. Changes load before the next task. The CLI equivalent is
`python scripts/setup_models.py --all`. Anthropic and Gemini use their OpenAI-compatible endpoints.

Existing entries with `base_url` and `api_key_env` still load. Entries with a `provider` inherit
the endpoint and credential from `providers`, and `routes` maps each role to its default
model entry name. Legacy `NVIDIA_API_KEY_*` names still resolve. New configurations can
use `MODELS_API_KEY`, role-specific keys or one `MODELS_<PROVIDER>_API_KEY` per provider.
Keys entered in the dialog go to Windows Credential Manager. A Vision
selection alone does not enable sending PC screenshots to a model.

```json
{
  "models": [
    {"name": "fast-main",     "model_id": "<model id from provider>", "task": "fast",
     "base_url": "https://integrate.api.nvidia.com/v1", "api_key_env": "MODELS_API_KEY_FAST",
     "supports_tools": true, "max_tokens": 2048, "temperature": 0.2, "fallbacks": []},
    {"name": "reasoning-main","model_id": "<model id>", "task": "reasoning",
     "base_url": "https://integrate.api.nvidia.com/v1", "api_key_env": "MODELS_API_KEY_REASONING",
     "supports_tools": true, "max_tokens": 4096, "temperature": 0.3, "fallbacks": ["fast-main"]},
    {"name": "vision-main",   "model_id": "<model id>", "task": "vision",
     "base_url": "https://integrate.api.nvidia.com/v1", "api_key_env": "MODELS_API_KEY_VISION",
     "supports_tools": false, "max_tokens": 1024, "temperature": 0.1, "fallbacks": []}
  ]
}
```
Allowed `task` values: `fast, reasoning, coding, vision, embedding, asr, tts`.

## 6. `config/settings.yaml` (defaults to create)
```yaml
agent:
  max_steps: 15
  max_task_seconds: 600
  max_parallel_tasks: 1
  quiet_hours: ""
  progress_mode: plan
  plan: {enabled: true, role: reasoning, max_steps_in_plan: 12, timeout_s: 25}
  orient: {enabled: true}
  verify: {enabled: true, poll_tries: 3, poll_ms: 400}
  recover: {reflect_after_failures: 2, max_reflections_per_step: 2, max_replans: 3, ask_after_failures: 3}
cursor: {enabled: true, svg_path: assets/cursor.svg, size_px: 48, hotspot: [24, 14], speed: normal, keep_visible: true, show_label: true}
input: {mode: auto, pause_when_user_active: true, restore_cursor_position: true}
screen: {max_image_edge: 1280, capture_format: png, share_with_models: false}
storage: {screenshot_retention_days: 7, db_path: data/fultos.db}
security: {mode: normal, confirm_timeout_s: 120, kill_hotkey: "ctrl+alt+shift+k"}
channels: {telegram: {enabled: true}, voice: {enabled: false}}
api: {host: 127.0.0.1, port: 8765}
desktop:
  backend: auto
  binary: ""
  version_pin: ""
  timeout_s: 20
  snapshot_max_rows: 150
  allow_headed: false
```

### Optional desktop backend

After the owner approves installation, run the following in the interactive Windows session.

```powershell
node --version
npm install -g agent-desktop
agent-desktop version
agent-desktop status
python main.py --check
```

Node.js LTS supplies npm. An existing native installation can be selected with
`desktop.binary`. Keep `desktop.allow_headed` off for semantic controls.
`auto` uses the native Fultos drivers until the backend passes the benchmark.
See [doc 16](16_DESKTOP_BACKEND.md) for the Windows checks and fallback behavior.

## 7. First run
```powershell
python main.py --check      # validates env, models.json, permissions, DB, overlay, Telegram token
python main.py              # starts normally (tray icon + Telegram "Fultos online")
python main.py --debug      # console window + verbose logs
```

## 8. Run in background / autostart

Send `/voice on` or `/voice off` from Telegram to control speech on the PC's default audio
device. Under **+ → Voice**, choose whether to announce actions, the spoken language
and the installed voice preference. Hindi uses Hinglish cues with an available voice
when Windows has no Hindi voice. Use `/cursor on` or `/cursor off` to control the cursor.
`/screenshot` saves a file under `data/screenshots/` on the PC.

The pill's Internet grade reflects a small HTTP probe to the configured Fast model API.
Its tooltip shows the measured latency. The **−** button keeps the title, Settings and
the restore button visible.

```powershell
python scripts/install_autostart.py     # Task Scheduler "At log on", runs pythonw.exe main.py
python scripts/uninstall_autostart.py
```
For the exe: `python scripts/build_exe.py` → `dist/FultosAgent.exe` (PyInstaller `--noconsole --onefile`, bundle `assets/`, `config/`, `models.json`). Antivirus may flag unsigned automation exes — add an exclusion for `dist/`.

## 9. requirements.txt (pin ranges)
```
fastapi>=0.115
uvicorn[standard]>=0.30
pydantic>=2.7
pydantic-settings>=2.3
pyyaml>=6
httpx>=0.27
openai>=1.40
python-telegram-bot[job-queue]>=21
aiosqlite>=0.20
loguru>=0.7
PySide6>=6.7
pywin32>=306
pywinauto>=0.6.8
pyautogui>=0.9.54
pynput>=1.7
mss>=9.0
Pillow>=10.3
psutil>=6.0
pystray>=0.19
rapidocr-onnxruntime>=1.3
keyring>=25
send2trash>=1.8
pycaw>=20240210
screen-brightness-control>=0.23
mcp>=1.2
apscheduler>=3.10
# Phase 3 (voice) — keep in requirements-voice.txt
# faster-whisper, edge-tts, sounddevice, openwakeword
# dev: requirements-dev.txt → pytest, pytest-asyncio, pytest-cov, ruff, mypy, respx, OpenCV
```

## 10. Common setup problems
| Problem | Fix |
|---|---|
| `PySide6` import error | use 64-bit Python 3.11/3.12; reinstall `pip install --force-reinstall PySide6` |
| Telegram 409 Conflict | another instance polling; close old process |
| Cursor offset on laptop | DPI scaling; make sure `SetProcessDpiAwareness(2)` runs before any GUI import |
| Cannot control an app | app is elevated (run Fultos as admin) or protected (UAC prompt, secure desktop) |

## 11. Local task checks

Run `python scripts/dev_tool.py task "Downloads"` on the Windows desktop to use
the same task worker, model routing, gate, tools, and overlay as Telegram. The
CLI prints tool steps and the recorded outcome. It runs without Telegram polling.

## 12. Link and microphone

Doc 18 lists the Link, screen and microphone defaults. The WebSocket transport
comes from `uvicorn[standard]`. Link starts off. Use Settings → Link to enable it,
choose the LAN address, and copy the pairing key. The default port is 8766. The
firewall button requires the owner's UAC approval. Hotspots can use the Public profile.

Choose a configured audio transcription model in Settings → Models and the STT
source in Voice. `requirements-voice.txt` lists optional local audio dependencies.
`segno` in `requirements.txt` renders the pairing QR locally. OpenCV in the dev
requirements is used to check QR decoding in tests.
Phone capture and cloud STT work when Windows has no recording device. See
`PHONE_TEST.md` for the mock and real phone check sequence.

Automatic speech recognition tries a verified cloud route and keeps local
Whisper warm. Select Local to keep audio on the PC. `voice.mic_endpoint_ms`
defaults to 500 ms of silence; set it to 0 for release-only recording.

Grounded controls use Windows UI Automation and RapidFuzz. Optional Playwright
uses the installed Edge executable when \`agent.fast_path.edge_cdp\` is true.
It uses \`data/browser_profile\` and an ephemeral loopback DevTools port.
The existing Edge profile continues to work with the default setting.
