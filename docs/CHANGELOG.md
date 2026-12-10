# CHANGELOG

2026-12-10 W8 — Acknowledge tasks on the pill, retain verified results and
timings, and keep slow Telegram delivery outside the worker. The 125-run
replay reduced cutoffs from 99 to 3. Fix Calculator's hosted window identity
and reacquire a stale control before input. Keep recovery scoped to its
original action and continue verified dependencies.

2026-12-10 W7 — Prefer measured tool-capable Fast routes for short JSON
programs. Hedge with a second configured endpoint after 800 ms and cancel the
loser. Scope no-thinking generation parameters to supported endpoints.

2026-12-10 W6 — Add 67 golden commands and recorded compiler responses.
Support explicit Google search, new tabs, supervised note saves and window
close checks. Add owner-only Telegram /bad with local trace export.

2026-12-10 W5 — Warm the registered Start app catalog, reuse existing windows,
and verify Explorer folder identity and focus. Overlap observation with
compilation. Enable HTTP/2 connection pooling via the venv's h2 dependency.

2026-12-10 W4 — Index accessibility controls with UIA CacheRequest. Add
verified button presses, Calculator, selector memory, optional numbered vision
marks and the desktop action wrappers. Add RapidFuzz and Playwright to the Python
venv. Isolated Edge CDP verified scrolling and same-profile media selection.

2026-12-10 W3 — Prefer verified cloud speech recognition in Auto, reuse the
HTTP pool, and fall back to warm local Whisper on timeout. Dispatch alongside
transcript delivery and endpoint PC audio after 500 ms of silence.

2026-12-10 W2 — Add dependency scheduling, priority intake, stop-all, gated
volume, and one-use approval cards. Three registered apps verified in 0.79 s
on the cleanup replay. Mixed Calculator/YouTube still waits on playback.

2026-12-10 W1 — Route explicit compound commands through verified local steps.
Add a typed program, grounded single-call compiler, verified intent cache,
Windows event waiting and clarification for uncertain requests. In one
matched 25-case Telegram-handler round, cutoff failures fell from 19 to 1.
The replay includes cases that paused for clarification.

2026-12-10 W0 — Trace task stages with a monotonic clock in SQLite and
`logs/perf.log`. Add the recent `/perf` view and pill tooltip.
Synchronize the release metadata with the v0.7.0 commit.

## v0.7.0 — 2026-12-10

- Added verified YouTube and Windows compound workflows and faster local transcription.
- Added multiple provider profiles, verified model discovery and role selection.
- Added spoken progress, voice preferences, the pill minimize button and API latency grade.

2026-12-09 H4 — Announce gated desktop actions through the PC's speakers.
Save spoken language and voice preferences and show the selected Windows fallback
in Settings. Add a provider latency grade and a minimize button that keeps the
task title, Settings and restore. Exercised the live window controls and
inspected desktop captures of the pill and Voice page.

2026-12-09 H3 — Size Whisper's encoder input to short recordings and use
compact command hotwords. The regular decoder still handles longer or uncertain
audio. Live Link mock-phone audio returned transcripts in 372–501 ms, including
odd chunk boundaries and an empty final chunk. 18 voice tests passed.

2026-12-09 H2 — Added named providers, generic MODELS credentials, Test all,
verified role discovery and Automatic ranking across providers. Kept existing
manual defaults. Groq verified Fast in 224 ms and ASR in 345 ms. NVIDIA
verified Fast in 688 ms and Vision in 1,358 ms in the import run.

2026-12-09 H1 — Route the reported YouTube plus Notepad or Installed apps
requests as small, gated plans without LLM calls. Verify exact Notepad text,
the Installed apps heading, the Edge address and YouTube playback. Windows
checks through the Telegram handler returned both two-step results and a
verified pause. A repeat request reused the already playing YouTube video.

2026-12-09 G4 — Removed the empty process log and obsolete PID marker. Open
category log files on the first write and keep routine tool discovery and DB
startup details at debug level. Reviewed the Android PCM client and documented
its utterance timeout and message handling update. 593 tests, Ruff, and the
Windows startup check passed. The handset run remains a separate live check.

2026-12-09 G3 — Warm cached Whisper Small in a background thread. For short
commands, reuse one encoder result for language detection and transcription.
Windows Link mock audio returned Notepad and Downloads replies. Local STT took
4.132 s and 2.862 s in auto language. Task start followed each transcript by
4 ms and 3 ms respectively. 37 focused tests passed.

2026-12-09 G2 — Persist tool arguments, observations and verification with each
plan step. Require evidence before completion and retain recovery if planning
falls back. Default to 15 iterations. The Windows worker read both test files
and returned their exact contents. An integration run recovered from two wrong
paths, replanned and completed every step.

2026-12-09 G1 — Route standalone Hindi, Hinglish and English media commands
locally. Search the cleaned title in the existing Edge YouTube tab, play a
recommendation from that tab, pause the player and verify scrolling. Windows
live checks covered `song chalao`, `BbY WOW`, next, pause and both directions.
The verified next and pause actions took 4.61 s and 1.85 s in one run.

2026-12-09 F4 — Reviewed the Link and QR PNGs at 100%, 125%, and 150% in two
passes. Enlarged the QR modules and tightened the card layout. Minimum reviewed
text contrast was 5.39:1. All three QR PNGs and a Windows desktop capture with a
demo key decoded exactly. Updated the phone and security docs. 573 tests, Ruff,
and `main.py --check` passed. The handset camera and app still need a live check.

2026-12-09 F3 — Added on-demand pairing QR and Copy link to desktop Link.
Windows Settings and the pill open the same card. It closes on key rotation,
Link off or after 60 seconds. Segno 1.6.6 installed on Python 3.13, and OpenCV
decoded the painted QR back to the exact URI. 33 focused tests passed.

2026-12-09 F2 — Bound STT to 28 seconds and return an idle status with every
recording outcome. Send setup guidance to the phone, pill and Voice page when
the available routes fail. Windows mock phone sent an aligned, odd-split and
empty-last WAV. Whisper Small int8 returned “Open Notepad” in 6.435 s, 3.607 s
and 2.956 s, followed by a task reply on each connection. Cancellation returned
idle without an STT call. 32 focused tests passed.

2026-12-09 F1 — Carry split PCM16 bytes between chunks and accept empty final
frames. Malformed media discards only its recording. A live WebSocket test
received `BAD_MEDIA` and started a new recording on the same connection. Link
logs audio counts, end reasons and duration. 20 focused tests passed.

2026-12-08 L9 — Windows mock phone paired over Wi-Fi, viewed the live desktop,
and sent a WAV that opened Notepad. The client received status, plan and reply.
The full run sent 144 JPEGs at 7.14 fps server-side (7.09 client-side), 62,337 B
mean, 113.8 ms mean capture and encode, 0–26 ms ping RTT, and 163.2% process CPU
on a one-core basis during concurrent STT. Local STT took 11.197 s. The sixth
bad key was rate-limited, key rotation disconnected the client, and pill Stop
closed the socket, port and agent in 2.35 s. With zero microphone inputs the
pill showed No mic. 537 tests, Ruff and `main.py --check` passed. See `PHONE_TEST.md`
for the remaining handset, hotspot, hardware mic, UAC and cloud ASR checks.

2026-12-08 L8 — Added `/link status`, `/link regen`, and `/link off`. Windows
callbacks verified all three controls. Voice and Link log status and latency
locally. Telegram receives Link replies only with mirroring enabled.

2026-12-08 L7 — Replaced Settings tabs with six sidebar pages and model role
pickers. Reviewed 45 renders at 100%, 125%, and 150% after two passes. Improved
number fields and placeholder contrast. Text palette minimum was 4.98:1.
The live provider Test listed 32 configured NIM models.

2026-12-08 L6 — Rebuilt the status pill using the burgundy palette. Added mic
level, viewing state, transcript, task step, double-click collapse, and edge
snap. Checked Stop, saved position, and collapse in Qt and viewed the native
Windows pill render.

2026-12-08 L5 — Added adapter, port and key-mode controls, a listener test and
the UAC firewall action. The Windows mock client paired over the Wi-Fi adapter
address. Verified the local-subnet rule arguments in tests.

2026-12-08 L4 — Added PortAudio input discovery, push-to-talk and a level test.
Windows reported zero inputs. The pill showed No mic and the overlay stayed ready
after the microphone control was used.

2026-12-08 L3 — Installed faster-whisper and sounddevice on Python 3.13. Local
Whisper Small int8 transcribed the mock phone WAV as “Notepad kholo”. Windows
opened Notepad and the client received status, plan and reply. Tested cloud
fallback with a stub; the configured NIM catalog showed 32 models and no ASR entry.

2026-12-08 L2 — Stream changed desktop JPEGs with adaptive backpressure and a
desktop privacy acknowledgement. Viewed a Windows PNG with the SVG cursor and
the pairing key masked. 44 frames at 7.32 fps, 58,687 bytes mean, 0–1 ms ping RTT,
102.6 ms mean capture and encode, and 37.3% process CPU during the run.

2026-12-08 L1 — Added opt-in Link listener, HMAC pairing, one controller, lockout,
local controls and mock phone. Windows verified `ready`, `pong`, five `BAD_KEY`
responses, sixth `RATE_LIMITED`, audit entries, and closure of the disabled port.

## v0.4.0 — 2026-12-07

- Play the first available YouTube video in Edge and confirm that its timer advances.
- Scroll Edge in either direction and verify page movement. Standalone play and scroll requests use one gated tool call with zero model calls.
- Drag the status pill and keep its position across restarts. Stop cancels active and queued tasks and shuts down the agent.
- Verified YouTube playback, wheel scrolling, pill placement, and shutdown live on Windows. All 504 tests, Ruff, and startup checks passed.

2026-12-07 T1.12a — Added a draggable status pill and a Stop button. Windows
restarted the pill at the saved position. Clicking Stop during a gated wait closed
the process and overlay in 0.52 seconds and cancelled the active and queued tasks.

2026-12-07 T1.11a — Added gated single-step YouTube playback and Edge scrolling.
Windows playback advanced from 0 to 2 seconds. YouTube results scrolled down to
12.7% and back to the top. Corrected native wheel direction.

## v0.3.0 — 2026-12-07

- Plan multi-step requests and persist task progress. Verify results and recover within a bounded number of attempts.
- Track task progress in the Telegram checklist and inspect the active plan with `/plan` and `/status`.
- Discover the optional agent-desktop backend, read accessibility controls, and keep native tools available as a fallback.
- Reuse matching open app windows and Explorer folders. Live Windows checks confirmed reuse for VS Code and Notepad.
- Windows checks verified Downloads, a YouTube results title in Edge, and the gate's refusal to delete a scratch file.
- Verified accessibility bounds with agent-desktop 1.4.0 in an isolated private state directory. 474 tests and Ruff passed.

2026-12-07 — Reuse open app and folder windows. Live VS Code and repeated Notepad opens reused existing handles. Verified agent-desktop 1.4.0 window and element bounds, and adapted the read-only commands to its JSON protocol.

2026-12-07 D2 — Added the four read-only desktop tools, private-value filtering, and runtime tool visibility. All 467 Windows tests and Ruff passed. Startup checks passed with the fake binary and with native fallback.

2026-12-07 D1 — Added desktop CLI discovery, JSON envelopes, ref tracking, and startup checks. 26 tests passed. Windows startup reported SKIP without the binary and OK with the fake subprocess.

2026-12-07 I8 (partial) — Added the local task runner and plan scenarios. Confirmed Downloads, an Edge YouTube results title, and gate denial on Windows. Notepad saving, Calculator display readback, and process-loss acceptance remain open.

2026-12-07 I7 — Added ten unverified desktop playbooks and bounded retrieval for planning and execution. 83 targeted tests passed. Windows selected the Notepad and Save As procedures for the smoke prompt.

2026-12-07 I6 — Rewrote the executor rules, added Telegram plan progress, `/plan`, `/status` step information, and verified outcome text. 123 targeted tests passed and Windows startup checks discovered `/plan`.

2026-12-07 I5 — Added recovery from repeated failures, model escalation, owner-question policy, and denied-call deduplication. 132 targeted tests passed. The live reflector proposed `windows.list_windows` for a failed foreground lookup.

2026-12-07 I4 — Added objective checks, bounded polling, executor verdicts, and verified step advancement. 137 targeted tests passed. Live verification confirmed the foreground title and scratch-file contents.

2026-12-07 I3 — Added the planner, JSON repair, and gated progress and replan tools. 68 targeted tests passed. The configured fallback produced a four-step Calculator plan live.

2026-12-07 I2 — Added Windows orientation and rebuilt the task-state block each step. The loop guard reuses the local screen hash. 40 targeted tests passed and the live UIA smoke returned 3 rows.

2026-12-07 I1 — TaskState rendering and serialization, atomic migration 002 and plan storage. 34 targeted tests passed and the live database reached schema v2.

## v0.2.2 · 2026-12-07

- Added the desktop status pill and provider settings with separate model defaults for Fast, Reasoning, Coding, and Vision.
- Added Microsoft Edge website and search tools, with YouTube for music requests.
- Added visible Windows Start app launches, a smoother virtual cursor, PC speech, local screenshots, and a portable Windows launcher.

2026-12-07 — Added provider settings and role defaults in the desktop pill, Microsoft Edge
browser tools with YouTube search, live connection and task status, and smoother cursor motion.

2026-12-06 — Screenshots and speech stay on the PC. Telegram controls voice and cursor visibility.
Named app launches click through Windows Start and verify an app window opened.

2026-12-06 — Telegram now sends captured screenshots, handles direct screenshot requests,
and keeps model tool markup out of replies. Added opt-in spoken replies via `/voice on|off`.

Format: YYYY-MM-DD T<id> — summary — files touched
2026-12-04 T0.1 — Created project scaffold and default config files — project metadata, config, package initializers, tests initializers
2026-12-04 T0.2 — Added validated YAML/environment settings loading and project path helpers — fultos/core/config.py, fultos/utils/paths.py
2026-12-04 T0.2 — Added config unit coverage — tests/unit/test_config.py
2026-12-04 T0.3 — Added rotating category logger with secret masking and unit coverage — fultos/core/logger.py, tests/unit/test_logger.py
2026-12-04 T0.1 — Rebuilt scaffold from empty tree (folder tree, package inits, pyproject, requirements*, .gitignore, .env.example, models.json, mcp_servers.json, config/*.yaml, tests/unit/test_scaffold.py) — root config + fultos/**/__init__.py + tests/unit/test_scaffold.py
2026-12-04 T0.2 — Rebuilt config loader (pydantic-settings: env FULTOS_ > .env > settings.yaml, clear ConfigError for missing/invalid keys) + path helpers — fultos/core/config.py, fultos/utils/paths.py, tests/unit/test_config.py
2026-12-04 T0.3 — Rebuilt category logger (logs/<category>.log, 10 MB × 5 rotation, secret-redaction filter, debug console sink) — fultos/core/logger.py, tests/unit/test_logger.py
2026-12-04 T0.3 — Decision: logger redacts with local patterns until security/secrets.py lands (T1.2), then delegates to secrets.redact — docs/DECISIONS.md
2026-12-04 T0.4 — Storage layer: Database (WAL/FK/busy_timeout + ordered migration runner), 001_init.sql DDL, 10 repositories, utils/time.py — fultos/storage/db.py, fultos/storage/migrations/001_init.sql, fultos/storage/repositories/*.py, fultos/utils/time.py, tests/unit/storage/*
2026-12-04 T0.5 — Core plumbing: event bus (pub/sub, wildcard, failure isolation), shared errors, lifecycle (single-instance Global mutex, DPI awareness, shutdown hooks) — fultos/core/event_bus.py, fultos/core/errors.py, fultos/core/lifecycle.py, tests/unit/test_event_bus.py, tests/unit/test_lifecycle.py
2026-12-04 T0.6 — Tool contract + registry: Tool/ToolResult/Risk/ToolContext, auto-discovery with broken-file skip, per-tool timeout, error isolation, audit-hook stub (real gate+audit in T1.2 before any caller exists) — fultos/tools/base.py, fultos/tools/registry.py, tests/unit/tools/*
2026-12-04 T0.7 — Entrypoint: main.py (--check/--debug, DPI-first startup), core/app.py (FultosApp start/stop/run + 8-item --check), tests — main.py, fultos/core/app.py, tests/unit/test_app.py, docs/09_PROJECT_IMPLEMENTATION.md, README.md
2026-12-05 T1.1 — LLM layer: openai_compat wrapper (timeout, 2 jittered retries, streaming, tool-call parsing, ReAct JSON fallback), llm_client (routing + fallbacks fail-over + usage accounting), model_router (06 §4 rules), models.json loader in core/config, scripts/dev_tool.py --llm-smoke, fake-NIM server tests; restored .env.example (owner had renamed it to .env) — fultos/integrations/openai_compat.py, fultos/brain/llm_client.py, fultos/brain/model_router.py, fultos/core/config.py, fultos/core/errors.py, scripts/dev_tool.py, tests/fakes/fake_llm.py, tests/unit/integrations/, tests/unit/brain/, tests/unit/test_config.py, tests/unit/test_dev_tool.py, .env.example
2026-12-05 T1.2 — Security core: gate (7 steps of 11 §4, confirm stub auto-denies until T1.10, GateToken), risk_classifier (11 §5 blocklist/segments/unknown=HIGH), permissions (deny-list globs), auth (owner id + bearer + 3-strike alert), audit (redacted append-only), secrets (11 §7 value+pattern redaction, logger now delegates) — fultos/security/{gate,risk_classifier,permissions,auth,audit,secrets}.py, fultos/core/logger.py, tests/security/*, docs/09_PROJECT_IMPLEMENTATION.md
2026-12-05 T1.3 — Drivers: mss capture (grab/save/crop/downscale, JPEG q80), monitors (physical-px geometry, clamp, DPI scale), win_api (DPI-aware v2, find/activate with Alt-key trick), processes (list/find/kill via psutil), powershell + cmd (non-interactive, UTF-8 chcp, hard timeout kills process tree, truncated output) — fultos/drivers/screen/{capture,monitors}.py, fultos/drivers/windows/{win_api,processes}.py, fultos/drivers/shell/{powershell,cmd}.py, tests/unit/drivers/*
2026-12-06 T1.4 — Safe tools: meta.done/wait/ask_user (bus ask_user.requested + future reply), screen.screenshot (full/monitor/region, png/jpg, downscale), windows.list_windows/list_processes, files.list_dir/read_file (truncation, binary guard, dir check), system.system_info/clipboard_get, shell.run_command (powershell|cmd, timeout, exit/stderr as data); Tool became Generic[P] + <Tool>Params naming (DECISIONS) — fultos/tools/{meta,screen,windows,files,system,shell}/*, fultos/tools/base.py, tests/unit/tools/*, docs/09_PROJECT_IMPLEMENTATION.md, docs/DECISIONS.md
2026-12-06 T1.5 — Brain loop: prompts/system.md (06 §3 rules), context_builder (message assembly, untrusted_data wrap, visual-check screenshot attach), loop_guard (step/time/token budgets, repeat + no-progress detectors, cancel/pause), agent_loop (06 §2 observe→think→act, gate before every tool, meta.done stop), task_manager (FIFO single-worker queue, cancel/pause via guard, usage + task.* events), YAML scenario runner + "list my windows" scenario — fultos/brain/prompts/system.md, fultos/brain/{context_builder,loop_guard,agent_loop}.py, fultos/core/task_manager.py, fultos/tools/registry.py (schemas()), tests/fakes/fake_llm.py (ScriptedLLM), tests/unit/brain/*, tests/unit/test_task_manager.py, tests/agent/*, docs/07_FILE_TREE.md, docs/09_PROJECT_IMPLEMENTATION.md
2026-12-06 T1.6 — Telegram channel: channels/base.py (InboundMessage/OutboundEvent/ConfirmRequest/Channel ABC, 05 §4), telegram/auth.py (owner-only, silent drop + audit_denied), formatter.py (MarkdownV2 escape, 4096 chunking that never splits an escape pair, secrets.redact), handlers.py (route → commands /start /status /stop /screenshot, 06 §9 busy prompt, Notifier: 👀 anchor → rate-limited ▶ edits ≤1/1.2s → ✅/❌/⏹ final edit), bot.py (PTB manual polling on the shared loop, set_my_commands, error handler that never kills polling); app.py wires channel + task_manager.deliver_answer (meta.ask_user replies); agent_loop emits task.progress per progress_mode; --check telegram item (was [SKIP]) — fultos/channels/base.py, fultos/channels/telegram/{bot,handlers,auth,formatter}.py, fultos/core/{app,checks}.py (checks split from app.py), fultos/core/task_manager.py, fultos/brain/agent_loop.py, tests/unit/channels/*, tests/integration/test_telegram_flow.py, tests/unit/{test_app,test_task_manager}.py, tests/unit/brain/test_agent_loop.py, docs/07_FILE_TREE.md, docs/09_PROJECT_IMPLEMENTATION.md
2026-12-06 bugfix (owner live run `main.py --debug`) — win_api: x64 argtypes/restype for EnumWindows/IsWindowVisible/GetWindowTextW/FindWindowW/GetWindowRect/SetWindowPos/… + guarded `_enum_windows` callback (an exception was swallowed by ctypes and ended the walk) → `windows.list_windows()` went from 0 to the real window list; gate: deny-list path scan now only reads path-bearing params (`path`, `cwd`, `command`, `*_path`, …) so free text (meta.ask_user question, meta.done summary) that merely MENTIONS a denied path is no longer denied — tests added in tests/security + tests/unit/drivers/windows; owner's models.json (8 real ids) + scripts/setup_models.py adopted: models.json tests became content-agnostic, script lint-fixed, tree line added; owner's `bot._out_edit` MarkdownV2 escaping fix kept — fultos/drivers/windows/win_api.py, fultos/security/gate.py, tests/security/test_gate.py, tests/unit/drivers/windows/test_win_api.py, tests/unit/test_config.py, tests/unit/brain/test_model_router.py, scripts/setup_models.py, docs/07_FILE_TREE.md
2026-12-06 T1.7 — input driver chain (03 §6): drivers/input/base.py (InputDriver contract, Unsupported/InputError, Button), sendinput_driver.py (absolute virtual-desktop SendInput batches, Unicode type_text with newline→enter, VK-name map, owner cursor save + owner-active pause), uia_driver.py (pywinauto UIAElementInfo.from_point → Invoke, no mouse movement, background-safe), postmsg_driver.py (WM_MOUSEMOVE/LBUTTONDOWN+UP/WHEEL/CHAR/KEYDOWN→foreground, screen→client, falls through when apps ignore posted input), selector.py (auto=uia→postmsg→sendinput per action, explicit uia|postmsg|real, `pause` before real mouse, `<action> via <driver>` → logs/mouse.log 15 §3), user_activity.py (GetLastInputInfo idle, wait_until_idle, cursor save/restore) — fultos/drivers/input/{base,user_activity,sendinput_driver,postmsg_driver,uia_driver,selector}.py, tests/unit/drivers/input/test_*.py (6 files), docs/07_FILE_TREE.md, docs/09_PROJECT_IMPLEMENTATION.md
2026-12-06 T1.1 smoke closed — `python scripts/dev_tool.py --llm-smoke` → SMOKE OK for all 8 owner-filled models (fast/reasoning/coding/vision × main/backup); owner's models.json + .env keys verified live
2026-12-06 T1.9 — mouse/keyboard/window tools (01 FR-1/FR-4, 03 §6, 06 §2): drivers gained `drag` (sendinput batched press→interpolated path→release; postmsg single-window press/path/release, cross-window = Unsupported) + selector `perform(..., args=)` for variadic `hotkey(*keys)`; new drivers/windows/win_state.py (ShowWindow minimize/maximize/restore, PostMessage WM_CLOSE graceful close, windows_for_pid, overlay_target = window center, resolve_window = hwnd→title) + drivers/windows/uia_walk.py (BFS UIA tree walk depth/row-limited, find by automation_id/name, element center); tools/base gained input_mode/pause_for_owner/show_intent (overlay-first, missing overlay never fails the tool); 17 new tools — mouse/{move,click,double_click,right_click,drag,scroll} (overlay glides first, auto=uia→postmsg→sendinput, MEDIUM/LOW per 11 §3), keyboard/{type_text,press_key,hotkey}, windows/{focus_window,minimize,maximize,close_window (LOW/LOW/LOW/MEDIUM — WM_CLOSE never a kill), open_app (os.startfile → ShellExecute, no shell string, param `app_path` so gate path-scan applies), close_app (HIGH: WM_CLOSE all windows of matched pids, survivors reported not killed), ui_tree (SAFE read-only rows for the LLM), ui_click (find by automation_id → overlay glides to center → driver-chain click)}; app.py now owns OverlayClient (start/stop lifecycle, TaskManager gets overlay= → ToolContext.cursor), --check overlay went [SKIP]→[OK] (imports + owner's svg present); tests/fakes/fake_cursor.py records show/move order — fultos/tools/mouse/* (6), fultos/tools/keyboard/* (3), fultos/tools/windows/{focus_window,open_app,close_app,minimize,maximize,close_window,ui_tree,ui_click}.py, fultos/drivers/windows/{win_state,uia_walk}.py, fultos/drivers/input/{base,sendinput_driver,postmsg_driver,selector}.py, fultos/tools/base.py, fultos/core/{app,task_manager,checks}.py, tests/fakes/fake_cursor.py, tests/unit/tools/{mouse,keyboard}/*, tests/unit/tools/windows/test_{window_state_tools,app_and_ui_tools}.py, tests/unit/drivers/**, tests/unit/test_app.py, docs/07_FILE_TREE.md, docs/09_PROJECT_IMPLEMENTATION.md
2026-12-06 T1.8 — overlay cursor (02 §2, 03 §4, 05 §4): cursor/cursor_state.py (JSON-lines protocol encode/decode, STATE_VALUES), cursor/animator.py (pure math: ease-in-out, 150–400 ms glide / fast=40 ms, human Bezier, ripple, idle 50 %→fade after 5 s, caret blink, glow pulse, error flash), cursor/overlay_client.py (spawns `python -m fultos.cursor.overlay_process`, sends show/hide/move/click/state/label, computes ms from cursor.speed, restarts a crashed child up to 3× then disables itself — agent keeps working, never raises), cursor/overlay_process.py (PySide6 frameless transparent always-on-top click-through window over the virtual desktop, WS_EX_LAYERED|TRANSPARENT|NOACTIVATE|TOOLWINDOW, stdin reader thread, {"evt":"ready"}, stdin EOF → quit so no orphan overlays), cursor/painter.py (SVG load + built-in arrow fallback + all 02 §2 state visuals; split out to keep both files ≤200 lines); dev_tool gained the `cursor` subcommand — live 09 check ran: ready → glide to 500,500 → clean stop, RC=0; crash resilience verified by tests (restart 1/1 → disable → sends become no-ops); tests/fakes/fake_overlay.py speaks the protocol without Qt — fultos/cursor/{cursor_state,animator,overlay_client,overlay_process,painter}.py, tests/fakes/fake_overlay.py, tests/unit/cursor/* (5 files), scripts/dev_tool.py, docs/07_FILE_TREE.md, docs/09_PROJECT_IMPLEMENTATION.md
