# 05 — API (local FastAPI + internal contracts)

FastAPI runs inside the main process, bound to `127.0.0.1:8765` ONLY (never `0.0.0.0`). Every request needs header `Authorization: Bearer <FULTOS_API_TOKEN>` (from `.env`, generated at first run if missing). Files: `fultos/api/server.py` + `fultos/api/routes/*.py` (one router per file).

## 1. REST endpoints
| Method | Path | File | Purpose |
|---|---|---|---|
| GET | `/health` | `routes/status.py` | `{ok, version, uptime_s}` (no auth) |
| GET | `/status` | `routes/status.py` | agent state, current task, overlay up?, channels up?, model health |
| POST | `/tasks` | `routes/tasks.py` | body `{text, attachments?, channel?}` → `{task_id}` (async, returns immediately) |
| GET | `/tasks` | `routes/tasks.py` | list, `?status=&limit=&offset=` |
| GET | `/tasks/{id}` | `routes/tasks.py` | task + steps |
| POST | `/tasks/{id}/cancel` | `routes/tasks.py` | cancel running task |
| POST | `/control/pause` `/control/resume` `/control/kill` | `routes/control.py` | agent-wide controls (`kill` = stop task + hide cursor + pause) |
| GET | `/tools` | `routes/tools.py` | list registered tools (name, description, risk, params schema) |
| POST | `/tools/{name}/run` | `routes/tools.py` | run a single tool directly (debug; still passes security gate) |
| GET/POST | `/confirmations` , `/confirmations/{id}/resolve` | `routes/confirm.py` | list pending; resolve `{decision: allow_once|allow_task|deny}` |
| GET/POST/DELETE | `/memory`, `/memory/{id}` | `routes/memory.py` | CRUD memories |
| GET/POST/PATCH/DELETE | `/schedules` | `routes/schedules.py` | CRUD schedules |
| GET/POST/DELETE | `/watchers` | `routes/watchers.py` | CRUD watchers |
| GET | `/screenshot` | `routes/screen.py` | `?monitor=&region=x,y,w,h` → PNG |
| GET | `/logs/{category}` | `routes/logs.py` | tail last N lines |
| GET | `/config` / PATCH `/config` | `routes/config.py` | read (secrets redacted) / update non-secret settings |
| WS | `/ws/events` | `routes/ws.py` | live event stream (see §3) |

## 2. Core schemas (Pydantic, `fultos/api/schemas.py`)
```python
class TaskCreate(BaseModel):
    text: str
    attachments: list[Attachment] = []      # {kind: image|file, path|b64}
    channel: Literal["api","telegram","voice","scheduler"] = "api"
    model_role: str | None = None            # force 'reasoning' etc.
    mode: Literal["strict","normal","trusted"] | None = None

class TaskOut(BaseModel):
    id: str; status: str; input_text: str; summary: str | None
    error: str | None; steps_count: int; created_at: str; finished_at: str | None

class ToolInfo(BaseModel):
    name: str; description: str; risk: int; params_schema: dict

class ConfirmResolve(BaseModel):
    decision: Literal["allow_once","allow_task","deny"]
```
Error format everywhere: `{"error": {"code": "string", "message": "human text", "details": {}}}` with proper HTTP status (400, 401, 403, 404, 409, 422, 500).

## 3. WebSocket event format (`/ws/events`)
Auth via `?token=` query or first message. Server pushes JSON:
```json
{"type":"task.progress","task_id":"…","ts":"…","data":{"step":3,"tool":"mouse.click","msg":"Clicking Save"}}
```
Types: `task.created|progress|finished|failed`, `tool.started|finished`, `confirm.requested|resolved`, `agent.paused|resumed|killed`, `screen.changed`, `log` . Client may send `{"type":"ping"}`.

## 4. Internal contracts (used by every module — keep stable)
```python
# channels → core
class InboundMessage(BaseModel):
    channel: str; user_ref: str; text: str = ""
    attachments: list[Attachment] = []; message_ref: str | None = None
    is_voice: bool = False

# core → channels
class OutboundEvent(BaseModel):
    kind: Literal["text","progress","image","confirm","done","error","typing"]
    task_id: str | None; text: str | None; image_path: str | None
    confirm: ConfirmRequest | None

class ConfirmRequest(BaseModel):
    id: str; tool: str; args: dict; risk: int; reason: str; expires_s: int

# overlay protocol (JSON lines over stdin of overlay process)
{"cmd":"show"} {"cmd":"hide"}
{"cmd":"move","x":812,"y":440,"ms":220,"curve":"ease"}
{"cmd":"click","x":812,"y":440,"button":"left"}   # ripple animation
{"cmd":"state","value":"thinking|typing|idle|error"}
{"cmd":"label","text":"Clicking Save"}
{"cmd":"quit"}
# overlay → core (stdout JSON lines)
{"evt":"ready"}
{"evt":"error","msg":"…"}
{"evt":"stop_requested"}                 # emitted by a click on the local Stop button
```

## 5. Telegram interface contract (`channels/telegram/`)
- Handlers: `handlers.py` (text/photo/voice/commands), `auth.py` (owner check), `formatter.py` (Markdown-safe escaping, 4096 char chunking), `confirm_buttons.py` (inline keyboard, callback_data `cf:<id>:<decision>`), `bot.py` (app wiring, polling).
- Rate limiting: edit progress message max 1×/1.2 s (Telegram flood limits).

## 6. MCP exposure
See `12_MCP_CONNECTION.md` — tool registry is mirrored as MCP tools when the MCP server is enabled.

## 7. Versioning
API prefix none in v1; add `/v1` when a second client exists. Breaking change → bump `API_VERSION` in `fultos/__init__.py` and log in `docs/CHANGELOG.md`.

## 8. Fultos Link

The phone app uses a separate opt-in WebSocket listener at `ws://<PC_IP>:8766/link`.
Doc 18 defines its challenge, messages, binary frames, and liveness. Phone tasks enter
through `InboundMessage` with channel `link`. The local API stays loopback-only.
