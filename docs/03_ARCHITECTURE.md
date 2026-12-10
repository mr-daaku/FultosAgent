# 03 — ARCHITECTURE

The optional compiled execution path and UI resource model are specified in
[19_FAST_PATH_AND_GROUNDING.md](19_FAST_PATH_AND_GROUNDING.md).

## 1. Tech stack (final decision)
| Layer | Choice | Why |
|---|---|---|
| Language | **Python 3.11+** | Best ecosystem for PC automation, vision, STT/TTS, Telegram, MCP. Fast to write, easy for AI to generate. |
| API server | **FastAPI + Uvicorn** | Async, typed (Pydantic v2), WebSocket built in. |
| Concurrency | `asyncio`; blocking libs via `asyncio.to_thread` | One event loop, no thread soup. |
| Telegram | `python-telegram-bot` v21+ (long polling) | No open ports, works behind NAT. |
| LLM client | `openai` SDK pointed at any OpenAI-compatible base_url (NVIDIA NIM default) | Provider-agnostic, tool calling support. |
| Screen capture | `mss` (fast) + `Pillow` | ~10 ms captures. |
| Input | `pywinauto` (UIA), `pywin32` (PostMessage), `pyautogui`/`pynput` (SendInput) | Three drivers, auto-selected. |
| OCR | `rapidocr-onnxruntime` (local) | No Tesseract install. |
| Overlay cursor | **PySide6** in a child process | Real transparent click-through window + SVG. |
| DB | SQLite (WAL) via `aiosqlite` | Zero setup, local. |
| Voice (later) | `faster-whisper` / NIM ASR, `edge-tts` or NIM TTS, `openwakeword` | Swappable via `models.json`. |
| Tray | `pystray` | Lightweight. |
| Packaging | PyInstaller (`--noconsole`) or Nuitka | Single exe. |

If the owner insists on JS for some parts: allowed only for tiny helper scripts. Core stays Python so there is ONE language for the AI builder to hold in its head.

## 2. High-level diagram
```
 Owner ─ Telegram text/voice ─┐
 Owner ─ Mic (later) ─────────┤
 Tray / local API ────────────┤
                              ▼
                     ┌────────────────┐
                     │ channels/*     │  normalize → InboundMessage
                     └───────┬────────┘
                             ▼
   ┌────────────── core/ (event bus, lifecycle, task manager) ──────────────┐
   │                                                                        │
   │  security/ ◄──► brain/ (agent loop: observe → think → act → verify)    │
   │      ▲                │  llm_client / model_router / memory            │
   │      │                ▼                                                │
   │      └────────► tools/registry ──► tools/<category>/<feature>.py       │
   │                       │                                                │
   │                       ▼                                                │
   │               drivers/ (input, screen, windows, shell)                 │
   │                       │                                                │
   │                       ▼                                                │
   │        cursor/ (overlay child process) ◄── JSON lines over stdin       │
   └──────────────┬─────────────────────────────────────────────────────────┘
                  ▼
        storage/ (SQLite)   api/ (FastAPI)   mcp/ (client+server)
```

## 3. Layers and strict dependency rules
Dependencies point DOWN only. Violations = bug.
1. `channels/`, `api/`, `tray/`  (I/O edges)
2. `core/` (task manager, event bus)
3. `brain/` (agent loop, planner, prompts, memory)
4. `security/` (gate between brain and tools — brain never calls a tool directly)
5. `tools/` (one file per capability)
6. `drivers/` (OS-specific code: input, screen, windows, shell)
7. `storage/`, `utils/`

- A **tool** may import `drivers`, `storage`, `utils`, `tools.base` only. Never another tool, never `brain`.
- `channels` never import `tools`. They only emit `InboundMessage` to `core` and render `OutboundEvent`.

## 4. Process model
- **Main process** (`main.py`): asyncio loop running FastAPI (uvicorn in-process), Telegram bot, agent runtime, scheduler, tray (own thread), hotkey listener (own thread).
- **Overlay process**: `python -m fultos.cursor.overlay_process`, spawned by `cursor/overlay_client.py`; receives JSON-lines commands on stdin (`{"cmd":"move","x":..,"y":..,"ms":200}`); auto-restarted if it dies; agent keeps working without it.
- **Optional workers**: STT worker process (model memory isolation) in Phase 3.
- Single-instance lock via named mutex (`Global\\FultosAgent`).

## 5. Core data flow (one task)
1. Channel emits `InboundMessage(channel, user_id, text, attachments, reply_to)`.
2. `security.auth` verifies owner. Else drop.
3. `core.task_manager` creates `Task` row, starts `brain.agent_loop.run(task)` as an asyncio Task (cancellable).
4. Loop builds context (system prompt + memory + recent chat + tool schemas) → `llm_client` → model returns tool calls or final answer.
5. For each tool call: `security.gate(tool, args)` → classify risk → maybe `confirmation` round-trip via the originating channel → `tools.registry.execute()` (timeout, try/except, audit row).
6. Result (+ optional fresh screenshot) appended to context. Repeat until `meta.done` or limits hit.
7. Final reply streamed to channel; Task row closed; memory updated.

## 6. Input drivers & the "separate cursor" (IMPORTANT)
Windows has one hardware cursor. FultosAgent therefore uses a **visual overlay cursor** plus an **input driver chain** (`drivers/input/`):
1. `uia_driver.py` — pywinauto UI Automation: find element by name/role and `invoke()`/`set_value()`. Does NOT move the real mouse, works on background windows. Preferred when an element can be resolved.
2. `postmsg_driver.py` — `PostMessage(WM_LBUTTONDOWN/UP, WM_CHAR)` to a window handle. Background-capable, but fails on many modern apps (Electron, games).
3. `sendinput_driver.py` — real `SendInput`. Moves the real mouse; saves and restores the owner's cursor position; pauses if owner is active.
Selection is configured with `input.mode: auto|uia|postmsg|real`. Auto tries UIA,
PostMessage, then SendInput. Auto skips posted keys for the foreground control
and posted clicks and wheel events for Chromium. Every pointer action first
animates the overlay cursor to the target.
All coordinates are **physical pixels in virtual-desktop space**; call `SetProcessDpiAwareness(2)` at startup; `drivers/screen/monitors.py` converts per-monitor.

## 7. Agent loop strategy (speed)
- Prefer **structured tools** (UIA tree, window list, shell) over pixel guessing — faster and cheaper.
- Vision only when needed: screenshot is downscaled (max 1280 px long edge) and sent to the `vision` model; text-only model for planning.
- Cheap model (`fast`) for routine steps, `reasoning` model on retry/complex planning (router in `brain/model_router.py`).
- Parallel tool calls allowed for read-only tools.
- Early exit: if model answers without tool calls, finish.

## 8. Tool contract (every feature file follows this exactly)
```python
# fultos/tools/base.py
class Risk(IntEnum): SAFE=0; LOW=1; MEDIUM=2; HIGH=3; CRITICAL=4

class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: str | None = None
    screenshot_path: str | None = None

class Tool(ABC):
    name: ClassVar[str]            # "mouse.click"  (category.feature)
    description: ClassVar[str]     # shown to the LLM
    risk: ClassVar[Risk]
    Params: ClassVar[type[BaseModel]]
    timeout_s: ClassVar[float] = 30
    @abstractmethod
    async def run(self, args: BaseModel, ctx: "ToolContext") -> ToolResult: ...
```
Each file `tools/<category>/<feature>.py` defines ONE class and ends with `TOOL = <ClassName>()`. `tools/registry.py` auto-discovers all `TOOL` objects via `pkgutil.walk_packages` at startup; a file that fails to import is skipped, logged, and reported — never crashes the app. `ToolContext` gives: `drivers`, `cursor`, `db`, `log`, `task_id`, `settings`.

## 9. Eventing
`core/event_bus.py`: in-process pub/sub. Events: `task.created|progress|finished|failed`, `tool.started|finished`, `confirm.requested|resolved`, `cursor.cmd`, `screen.changed`, `agent.paused|resumed|killed`. Channels and the API WebSocket subscribe; tools publish via `ctx`.

## 10. Error handling policy
- Tool error → `ToolResult(ok=False, error=...)` fed back to the LLM (it can recover).
- Repeated identical failing call 3× → loop aborts that strategy and asks the owner.
- Overlay/voice/MCP failures degrade gracefully (feature off, agent continues).
- Unhandled exception in a task → task `failed`, Telegram notice, stack trace in `logs/core.log`.

## 11. Configuration layers (later overrides earlier)
`config/settings.yaml` (defaults) → `config/permissions.yaml` → `.env` (secrets, owner id) → env vars. `models.json` holds all model entries (see `13_INTEGRATIONS.md`).

## 12. Performance budget
Screenshot capture ≤ 30 ms • overlay command ≤ 5 ms • tool dispatch overhead ≤ 10 ms • first LLM token ≤ 1.5 s with `fast` model.
