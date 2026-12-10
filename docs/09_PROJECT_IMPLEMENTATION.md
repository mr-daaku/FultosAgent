# 09 â€” PROJECT IMPLEMENTATION (roadmap + ordered build plan)

This is the builder AI's **work order**. Do tasks strictly in order. After each task: run its checks, tick the box, update `docs/CHANGELOG.md`. Never start a task whose dependencies aren't ticked. Never create files outside `07_FILE_TREE.md`.

## Working rules for the builder AI
1. Read `README.md`, then docs `01`â†’`08` before writing code. Re-read the relevant doc before each task.
2. One task = small diff. Commit message: `T<id>: <summary>`.
3. Every tool file follows the contract in `03_ARCHITECTURE.md Â§8` and has a unit test in the mirrored `tests/` path.
4. No source file over ~200 lines. Split by responsibility instead.
5. No hard-coded secrets, paths, or model ids. Use config.
6. Don't add dependencies not listed in `08_SETUP.md` without noting it in CHANGELOG.
7. If a spec is ambiguous, choose the simplest option consistent with the docs and write the decision to `docs/DECISIONS.md` â€” don't stop to ask unless it's security-related.
8. Don't "improve" or refactor unrelated files. Don't remove tests to make them pass.
9. At each phase end run the full test suite + the phase's acceptance checks.

## PHASE 0 â€” Scaffold (foundation)
- [x] **T0.1** Create folder tree + empty `__init__.py`, `pyproject.toml`, `requirements*.txt`, `.gitignore`, `.env.example`, config files. *Check:* `python -c "import fultos"`.
- [x] **T0.2** `core/config.py` (yaml + .env, pydantic-settings), `utils/paths.py`. *Check:* config loads, missing key gives clear error.
- [x] **T0.3** `core/logger.py` â€” per-category sinks into `logs/<category>.log`, rotation 10 MB Ã— 5, secret redaction filter. *Check:* test writes to `mouse.log`.
- [x] **T0.4** `storage/db.py` + `001_init.sql` + migrations runner + all repositories. *Check:* repo unit tests.
- [x] **T0.5** `core/event_bus.py`, `core/errors.py`, `core/lifecycle.py` (single instance, DPI awareness).
- [x] **T0.6** `tools/base.py`, `tools/registry.py` (auto-discovery, timeout, error isolation, audit hook stub). *Check:* a dummy tool registers; a broken tool file is skipped without crashing.
- [x] **T0.7** `main.py` + `core/app.py` skeleton, `--check`, `--debug` flags.

## PHASE 1 â€” Core agent (MVP: Telegram text â†’ real PC actions)
- [x] **T1.1** `integrations/openai_compat.py`, `brain/llm_client.py` (retries, timeout, streaming, tool calls), `brain/model_router.py`, `models.json` loader. *Check:* fake-server test + live smoke via `scripts/dev_tool.py`.
- [x] **T1.2** `security/auth.py`, `security/audit.py`, `security/permissions.py`, `security/risk_classifier.py`, `security/gate.py` (confirm flow stubbed as auto-deny for HIGH until T1.9).
- [x] **T1.3** Drivers: `drivers/screen/capture.py, monitors.py`, `drivers/windows/win_api.py, processes.py`, `drivers/shell/powershell.py, cmd.py`.
- [x] **T1.4** Tools (safe first): `meta/done, ask_user, wait`; `screen/screenshot`; `windows/list_windows, list_processes`; `files/list_dir, read_file`; `system/system_info, clipboard_get`; `shell/run_command`. One tool at a time with tests.
- [x] **T1.5** `brain/prompts/system.md`, `context_builder.py`, `loop_guard.py`, `agent_loop.py`, `core/task_manager.py`. *Check:* scenario test "list my windows" with fake LLM.
- [x] **T1.6** `channels/base.py` + `channels/telegram/*` (auth, text handler, commands `/start /status /stop /screenshot`, formatter, progress message editing). *Check:* e2e: message â†’ task â†’ reply.
- [x] **T1.7** Input drivers `drivers/input/*` (`sendinput_driver` first, then `uia_driver`, `postmsg_driver`, `selector`, `user_activity`).
- [x] **T1.8** Overlay: `cursor/overlay_process.py`, `animator.py`, `overlay_client.py`, `cursor_state.py`; protocol from `05_API.md §4`. *Check:* `scripts/dev_tool.py cursor move 500 500` shows the SVG cursor gliding; overlay crash doesn't kill app.
- [x] **T1.9** Mouse/keyboard tools: `mouse/move, click, double_click, right_click, drag, scroll`, `keyboard/type_text, press_key, hotkey`, `windows/focus_window, open_app, close_app, minimize, maximize, close_window, ui_tree, ui_click`. Each moves the overlay first.

## PHASE 1.5 — Agent intelligence and optional desktop backend

- [x] **I1** TaskState, migration 002, repository, and render tests.
- [x] **I2** Orientation and `agent.orient`, replace the `<task_state>` block each step, and reuse screen hashes in the loop guard.
- [x] **I3** Planner, planner prompt, `needs_plan`, `meta.plan_update` and `meta.replan`, with fallback when planning fails.
- [x] **I4** Verifier, check DSL, verdicts in tool results, and automatic step advancement.
- [x] **I5** Reflector, recovery, model escalation, and the ask-owner policy.
- [x] **I6** Rewrite the system prompt per doc 17 §10. Add the Telegram checklist, `/plan` and step info in `/status`.
- [x] **I7** Playbook retrieval, seed playbooks, and planner/task state hints.
- [ ] **I8** Run doc 17 §13 acceptance, mark only locally verified playbooks, and update docs 04/06/07/09 and the changelog.
- [x] **D1** Desktop envelope, driver, refs, fake binary, tests, `--check`, config, and binary ignore rules.
- [x] **D2** `desktop.snapshot`, `desktop.find`, `desktop.get` and `desktop.wait`, with untrusted data handling and runtime visibility.
- [ ] **D3** `desktop.click`, `desktop.set_value` and `desktop.act`. After install approval, check real Windows JSON and record the bounds fields in DECISIONS.
- [ ] **D4** Skills digest cache, desktop prompt rules, and the orientation skeleton hook.
- [ ] **D5** `desktop.open_surface` and `desktop.notifications`. Update docs 03/05/07/08/09/13.
- [ ] **D6** After benchmark approval, run `scripts/bench_desktop.py`, record `docs/BENCH.md`, and choose the default using doc 16 §9.

## Windows usability fixes

- [x] **T1.11a** Play the first visible YouTube video result in Edge using its accessibility tree, verify player progress, and fix Chromium scroll direction and input. Check playback and scroll on Windows with local screenshots.
- [x] **T1.12a** Add a movable status pill and a Stop button that shuts down FultosAgent. Check drag, restart position, and shutdown on Windows with local screenshots.

## v0.5.0 — Link and microphone

- [x] **L1** Link WebSocket, HMAC pairing, lockout, one controller, local enable/disable, audit, startup check and mock phone.
- [x] **L2** JPEG desktop stream, monitor support, capture privacy, backpressure and live metrics.
- [x] **L3** Phone PCM input, utterances and VAD, configured STT, task intake and replies.
- [x] **L4** PC microphone discovery, push-to-talk, level test and no-device handling.
- [x] **L5** LAN addresses, socket self-test and scoped firewall rule with UAC.
- [x] **L6** Glass status pill, mic and viewing state, transcript bubble, collapse, snap and position.
- [x] **L7** Settings sidebar, models and keyring, live controls and DPI snapshots.
- [x] **L8** Link and voice logs, Telegram Link controls, README and changelog.
- [x] **L9** Windows live acceptance and the real-phone checklist in `PHONE_TEST.md`. See doc 18.

## v0.6.0 — Link audio recovery and pairing QR

- [x] **F1** Accept split PCM16 samples and empty final frames. Recover from malformed audio frames in-session and log utterance metrics.
- [x] **F2** Send a terminal transcription result and idle status. Surface missing STT routes on the phone and desktop. Run the Windows mock-phone voice cases.
- [x] **F3** Add the v1 pairing URI and on-demand desktop QR. Test rendering, decoding and invalidation.
- [x] **F4** Render and inspect the Link page and QR at three DPI scales. Check the live desktop and update setup and security docs.

## Task execution and media follow-ups

- [x] **G1** Route playback, next, pause and scroll with verified Edge tab reuse.
- [x] **G2** Persist step evidence and enforce completion and recovery in the executor loop.
- [x] **G3** Warm local transcription and measure voice-to-action latency.
- [x] **G4** Reduce log noise, verify end to end and document Android changes.

## Fast workflows and desktop preferences

- [x] **H1** Route the reported compound requests to verified local tools and tighten Edge address checks.
- [x] **H2** Add generic model credentials, multi-provider discovery and automatic role routing.
- [x] **H3** Reduce PC transcription latency and measure it end to end.
- [x] **H4** Add spoken progress, voice preferences, connection quality and pill minimize.

## Command latency and grounding

- [x] **W0** Add latency tracing and run the live 25-command baseline.
- [x] **W1** Route skills, validated cache and one-call programs through the gate.
- [x] **W2** Schedule program dependencies and independent tasks with resource locks and approval.
- [x] **W3** Select a verified ASR route and dispatch one task as soon as the transcript is ready.
- [x] **W4** Ground UI actions with accessibility, browser locators and verified selectors.
- [x] **W5** Resolve installed applications and reuse warm desktop and provider state.
- [x] **W6** Build the golden-set evaluator and owner feedback flow.
- [x] **W7** Tune the compiler's provider, budget and fallback latency.
- [x] **W8** Acknowledge quickly and show evidence and timings on completion.

## PHASE 1 — Core agent completion

- [ ] **T1.10** Confirmation flow: `security/confirmation.py` + `channels/telegram/confirm_buttons.py` (Allow once / Allow for task / Deny, timeout). Replace the T1.2 stub.
- [ ] **T1.11** Remaining tools: `files/write_file, move_file, copy_file, delete_file (recycle bin), search_files, zip_files`; `shell/run_script, start_background, stop_background`; `system/*`; `browser/*`; `screen/ocr, find_text, find_image, describe`.
- [ ] **T1.12** Tray (`tray/tray.py`), kill switch (`security/kill_switch.py`, `core/hotkeys.py`).
- [ ] **T1.13** FastAPI (`api/*`) minimal: health, status, tasks, control, tools, ws.
- **Phase 1 acceptance:** PRD Â§7 criteria 1,2,3,4,5,7 pass.

## PHASE 2 â€” Safety, memory, automation
- [ ] **T2.1** `security/injection_guard.py`, full permissions.yaml rules (path allow/deny, command patterns), security tests.
- [ ] **T2.2** Memory: `brain/memory.py`, `memory/remember, recall, forget`, FTS search, auto-memory extraction, `/memory` command.
- [ ] **T2.3** Context compaction (`brain/compaction.py`). Planning and verification are in Phase 1.5.
- [ ] **T2.4** Scheduler: `scheduler/scheduler.py`, `schedule/*` tools, `/schedule` command.
- [ ] **T2.5** Watchers: `screen/watch, unwatch`, `drivers/screen/diff.py`, `scheduler/watcher_runner.py`.
- [ ] **T2.6** Remaining API routes, screenshot retention job, DB backup job.
- [ ] **T2.7** Autostart scripts, `--check` completeness, notification polish.
- **Acceptance:** PRD criterion 6 + watcher demo ("tell me when download ends").

## PHASE 3 â€” Voice
- [ ] **T3.1** Telegram voice notes â†’ `integrations/whisper_local.py` or NIM ASR â†’ same task pipeline (`channels/telegram/media.py`).
- [ ] **T3.2** TTS (`channels/voice/tts.py`, `integrations/edge_tts_provider.py`), `/voice on|off`.
- [ ] **T3.3** Live mic: `mic_stream.py` (VAD), `wake_word.py`, `stt.py`, `voice_channel.py`, barge-in, earcons.
- **Acceptance:** say "Hey Fultos, open notepad" â†’ done + spoken confirmation.

## PHASE 4 â€” Ecosystem & release
- [ ] **T4.1** MCP client + server (`12_MCP_CONNECTION.md`).
- [ ] **T4.2** Plugin loader for external tool folders (`plugins/` dir, same contract).
- [ ] **T4.3** Packaging `scripts/build_exe.py`, versioning, optional auto-update check.
- [ ] **T4.4** Performance pass vs budget in `03_ARCHITECTURE.md Â§12`; security review against `11_AUTH_AND_SECURITY.md` checklist; full QA per `14_TESTING_QA.md`.

## Definition of Done (per task)
Code + type hints â€¢ unit test â€¢ logs added (category log) â€¢ audit/events emitted â€¢ docs/File-tree updated if paths changed â€¢ CHANGELOG line â€¢ ruff + mypy clean â€¢ no secrets.

## Progress log
Keep `docs/CHANGELOG.md` as: `YYYY-MM-DD T<id> â€” summary â€” files touched`.

