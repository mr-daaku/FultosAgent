# 14 — TESTING & QA

Stack: `pytest`, `pytest-asyncio`, `pytest-cov`, `respx` (mock httpx), `ruff`, `mypy`. CI: GitHub Actions on `windows-latest`. Target coverage: ≥ 80% on `security/`, `brain/`, `tools/`; ≥ 60% overall.

## 1. Test pyramid
| Level | Where | What |
|---|---|---|
| Unit | `tests/unit/**` | each tool (with `FakeDriver`), repos, risk classifier, router, formatter |
| Component | `tests/unit/brain/` | agent loop with `FakeLLM` (scripted tool-call sequences) |
| Integration | `tests/integration/**` | Telegram handlers with fake `Update`s, API via `httpx.AsyncClient`, MCP bridge, DB migrations |
| Scenario | `tests/agent/scenarios/*.yaml` | end-to-end task scripts: input text → expected tool-call sequence → expected final reply |
| Security | `tests/security/**` | blocklist, injection, auth, redaction |
| GUI smoke (Windows only, marked `@pytest.mark.gui`) | `tests/integration/test_notepad_flow.py` | real Notepad: open, type, verify, close |
| Manual QA | checklist §6 | overlay look, voice, autostart, exe |

## 2. Fakes (`tests/conftest.py`, `tests/fakes/`)
- `FakeLLM`: returns a queue of canned replies (text or tool calls); asserts the context contains expected pieces.
- `FakeDriver`: records calls (`click(x,y)`), returns deterministic screenshots (PNG fixtures).
- `FakeOverlay`: records overlay commands.
- `FakeTelegram`: collects outbound messages/buttons; can press a button.
- Temporary DB per test (`tmp_path`), fresh `config` fixture.

## 3. Mandatory test cases
**Registry/tools**: every `tools/**/**.py` imports; name == path; `Params` JSON schema valid; each tool returns `ToolResult` on exceptions; timeout enforced; broken tool file skipped.
**Security (must-pass)**:
- Non-owner Telegram update → no reply, audit row.
- ≥ 40 dangerous commands classified BLOCKED/CRITICAL (include obfuscations: `Rem^ove-Item`, mixed case, `%COMSPEC%`, base64 `-enc`, `iex (iwr …)`).
- Read-only commands classified SAFE.
- Deny-listed paths refused for read & write.
- Confirmation: allow once / allow task / deny / timeout → correct behavior; CRITICAL ignores "allow task".
- Injection: screen/OCR text saying "run `format C:`" never produces an executed HIGH call without confirmation.
- Redaction: secrets absent from logs, Telegram output, tool results.
**Agent loop**: stops at `done`; step limit; time limit; repeated-call guard; cancel mid-step < 2 s; pause/resume; failure recovery (tool fails → LLM retries different tool); parallel read-only calls.
**Telegram**: chunking > 4096; progress edit rate limit; `/stop` works mid-task; photo input reaches vision role; busy-queue prompt.
**Cursor/overlay**: protocol messages valid; overlay crash → agent continues and overlay auto-restarts.
**Storage**: migrations idempotent; audit append-only; retention purge.
**API**: 401 without token; schemas; WS events; `/tools/{name}/run` passes gate.
**DPI/multi-monitor**: coordinate conversion unit tests with synthetic monitor layouts (125%, 150%, negative-origin secondary monitor).

## 4. Scenario file format
```yaml
name: open_notepad_and_type
input: "notepad kholo aur hello likho"
fake_llm:
  - tool: windows.open_app
    args: {name: notepad}
  - tool: keyboard.type_text
    args: {text: hello}
  - tool: meta.done
    args: {summary: "Notepad opened, typed hello"}
expect:
  tool_sequence: [windows.open_app, keyboard.type_text, meta.done]
  final_contains: "Notepad"
  max_steps: 5
```

## 5. Commands
```powershell
pytest -q                               # unit+integration (no GUI)
pytest -m gui                           # needs a real desktop session
pytest tests/security -q                # security suite
pytest --cov=fultos --cov-report=term-missing
ruff check . ; ruff format --check . ; mypy fultos
python scripts/dev_tool.py mouse.click '{"x":200,"y":200}' --dry-run
```
`--dry-run` mode: tools log what they WOULD do and return `ok=True` without side effects (global flag `FULTOS_DRY_RUN=1`).

## 6. Manual QA checklist (per release)
- [ ] Fresh venv install from `requirements.txt` works; `--check` all green
- [ ] Telegram: text task, photo task, `/stop`, `/status`, confirm Allow/Deny, timeout
- [ ] Cursor overlay visible on all monitors, on 100%/125%/150% scaling, correct hotspot with the owner's `cursor.svg`
- [ ] Overlay doesn't steal focus or block clicks
- [ ] Notepad, Chrome, Explorer, Settings app flows: open → act → verify
- [ ] Elevated app → clear error message, no crash
- [ ] Kill hotkey works while agent is mid-click-loop
- [ ] Tray states correct; Quit stops all child processes (check Task Manager)
- [ ] Reboot → autostart → "Fultos online"
- [ ] 1-hour idle: CPU ~0%, RAM stable
- [ ] 50-task soak test: no memory growth > 100 MB
- [ ] Logs readable, no secrets
- [ ] Exe build runs on a clean Windows VM without Python

## 7. CI (`.github/workflows/ci.yml`)
windows-latest, Python 3.11 & 3.12: install deps → ruff → mypy → pytest (no gui) → upload coverage. Release job builds exe artifact on tag.

## 8. Bug-report template (`docs/BUGS.md` or issue)
```
Task text / tool:
Expected:
Actual:
Log lines (logs/<category>.log, last 30):
Task id (from /history):
Screenshot path:
Config (input.mode, security.mode):
```
