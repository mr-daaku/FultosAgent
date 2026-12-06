# 15 — DEBUGGING

Design goal: **find the broken file in under 2 minutes without reading the codebase.**

## 1. Logging layout
- Per-category log files: `logs/core.log, brain.log, security.log, mouse.log, keyboard.log, screen.log, windows.log, shell.log, files.log, system.log, browser.log, memory.log, schedule.log, telegram.log, voice.log, cursor.log, api.log, mcp.log, storage.log`.
- Tool logs go to the file named after its category (`ctx.log` is pre-bound: `logger.bind(category="mouse", tool="mouse.click", task_id=...)`).
- Format: `2026-12-04 14:03:22.101 | INFO  | mouse.click | task=ab12 | clicked (812,440) via uia in 38ms`
- Levels: DEBUG (args, driver choice, timings) / INFO (actions) / WARNING (fallbacks, retries) / ERROR (failures with traceback).
- Rotation 10 MB × 5. Secrets redacted automatically.
- `python main.py --debug` → console + DEBUG everywhere. `FULTOS_LOG_LEVEL=DEBUG` for the exe via env.
- Telegram `/logs <category> [n]` (owner only) sends last n lines; API `GET /logs/{category}`.

## 2. Debug tools
| Command | Use |
|---|---|
| `python main.py --check` | validates env, keys, models (1-token ping), DB, overlay, bot token, permissions |
| `python scripts/dev_tool.py <tool> '<json>'` | run ONE tool in isolation (goes through gate; add `--dry-run`, `--no-gate` only in dev mode) |
| `python scripts/dev_tool.py cursor move 500 500` | test overlay alone |
| `python scripts/dev_tool.py llm fast "hello"` | test a model role alone |
| `python scripts/dev_tool.py replay <task_id>` | re-run a task's recorded tool calls with `FakeLLM` (reproduce bugs without spending tokens) |
| `GET /tools`, `GET /status` | what's registered / what's healthy |
| `data/screenshots/…` + `task_steps.screenshot_path` | see what the agent saw at each step |
| `sqlite3 data/fultos.db "select * from task_steps where task_id='…'"` | full step trace |
| Trace mode `agent.trace: true` | saves full LLM request/response JSON to `data/traces/<task_id>/` (contains screenshots — delete after) |

## 3. Symptom → cause → file
| Symptom | Likely causes | Look at |
|---|---|---|
| Bot silent | wrong `OWNER_TELEGRAM_ID`; token invalid; 409 conflict; polling crashed | `telegram.log`, `channels/telegram/auth.py`, `handlers.py` |
| "Tool not found" | tool file import error (skipped at startup) | `core.log` search "skipped tool", the tool file |
| Click lands off-target | DPI awareness set too late; multi-monitor offset; screenshot downscale not mapped back | `drivers/screen/monitors.py`, `utils/winutil.py`, `lifecycle.py`; verify with `screen.screenshot` + red-dot debug overlay (`cursor.debug_grid: true`) |
| Click does nothing | target app elevated/protected; wrong driver; app ignores PostMessage | `mouse.log` ("via …"), `drivers/input/selector.py`; try `input.mode: real` |
| Overlay not visible | overlay process dead; fullscreen exclusive app; SVG invalid | `cursor.log`, `cursor/overlay_process.py`; run `dev_tool cursor move` |
| Overlay steals clicks/focus | missing `WS_EX_TRANSPARENT/NOACTIVATE` | `cursor/overlay_process.py` |
| Cursor jerky | `speed: human` + low FPS; main thread blocked | `cursor/animator.py` |
| Agent loops | model not calling `meta.done`; verifier too strict; identical failing call | `brain.log`, `brain/loop_guard.py`, `prompts/system.md` |
| Agent "blind clicks" | prompt not enforcing look-first; screenshot not attached after action | `brain/agent_loop.py::needs_visual_check`, `prompts/system.md` |
| Slow responses | big screenshots; slow model chosen for routine step; sequential read tools | `model_router.py`, `utils/image.py`, `settings.yaml screen.max_image_edge` |
| Everything asks confirmation | `security.mode: strict`; classifier too aggressive; unknown cmd = HIGH | `security/risk_classifier.py`, `permissions.yaml` |
| Confirmation buttons do nothing | callback_data mismatch; confirmation expired; owner check on callback | `confirm_buttons.py`, `security/confirmation.py` |
| LLM 401/404 | wrong `api_key_env`/`model_id`/`base_url` | `models.json`, `.env`, `brain/llm_client.py`, `integrations/openai_compat.py` |
| LLM ignores tools | `supports_tools: false` for that model; schema too large | `models.json`, `registry.schemas()`, `meta.load_tools` |
| Shell command hangs | no timeout; interactive prompt | `drivers/shell/powershell.py` (use `-NonInteractive`), `tools/shell/run_command.py` |
| Unicode garbage in output | console code page | force UTF-8: `chcp 65001`/`$OutputEncoding` in `powershell.py` |
| High CPU idle | watcher interval too low; overlay animating forever; polling loop without sleep | `scheduler/watcher_runner.py`, `cursor/animator.py` |
| DB locked | long transaction; two processes | `storage/db.py` (WAL, busy_timeout=5000), single-instance lock |
| Exe won't start | missing bundled data (assets/config/models.json); antivirus quarantine | `scripts/build_exe.py` spec `datas=`, PyInstaller `--debug` |
| Autostart not working | task ran under wrong user/cwd; pythonw path | `scripts/install_autostart.py` (set working dir!) |
| Voice no input | mic permission; wrong device; VAD thresholds | `voice.log`, `channels/voice/mic_stream.py` |

## 4. Debug procedure (follow in order)
1. Reproduce with `dev_tool` on the single tool (or `replay <task_id>`).
2. Read the category log for that tool; run with `--debug`.
3. Check screenshot at the failing step.
4. Isolate: driver vs tool vs brain vs security. (Does `--no-gate` fix it? → security. Does `FakeLLM` replay fix it? → brain/model.)
5. Fix in the smallest file; add a regression test in the mirrored `tests/` path.
6. Update `CHANGELOG.md`; if a new failure pattern, add a row to the table above.

## 5. Common pitfalls (Windows automation)
- Set DPI awareness BEFORE importing Qt/pyautogui. Put in `main.py` first lines via `lifecycle.set_dpi_awareness()`.
- UIA can't see inside games/remote desktops/some Electron apps → fall back to OCR + coordinates.
- Windows blocks `SetForegroundWindow` from background processes → use the Alt-key trick or `AttachThreadInput` in `win_api.py::focus`.
- `pyautogui.FAILSAFE` (corner abort) should be disabled in favor of our kill switch; `PAUSE = 0` for speed.
- Clipboard typing is faster and Unicode-safe: `type_text` should paste via clipboard for long/Hindi text, restore clipboard after.
- Secure desktop (UAC, lock screen) cannot be automated — detect and tell the owner.
- Screenshots of protected windows (DRM, some banking apps) appear black — report it, don't loop.
- Antivirus may block `SendInput`-heavy unsigned exes.

## 6. Health self-check (runs every 5 min, `core/app.py`)
Checks: overlay alive, Telegram polling alive, DB writable, disk free > 1 GB, model ping (hourly), memory usage. Failures → WARNING log + (rate-limited) Telegram alert; auto-restart overlay/channels.

## 7. Crash handling
`sys.excepthook` + asyncio exception handler → log to `core.log` + `logs/crash/<ts>.txt` + Telegram "💥 Fultos crashed: <short>" on next start. Supervisor (tray process or Task Scheduler "restart on failure") relaunches within 10 s; crash-loop guard: > 3 crashes in 5 min → stay down and notify.
