# 07 — FILE TREE (single source of truth for paths)

Rule: **one feature = one file**, grouped by category folder. A bug in a feature means opening only that feature's file (plus `base.py` if the contract is involved). The builder AI must create files EXACTLY at these paths. New feature → add file in the right category + add a line to this tree.

```
FultosAgent/
├── AGENTS.md                       # standing workflow and release rules
├── README.md
├── main.py                         # entrypoint: starts core, channels, api, tray
├── run_fultos.bat                  # launches the installed agent from any folder on this PC
├── pyproject.toml
├── requirements.txt
├── .env.example                    # all keys, empty values
├── .gitignore
├── models.json                     # model entries: name, model_id, task(role), base_url, api_key_env, fallbacks
├── mcp_servers.json                # external MCP servers to connect to
├── assets/
│   ├── cursor.svg                  # OWNER puts his cursor here
│   ├── tray_icon.png
│   └── sounds/ (listening.wav, done.wav, error.wav)
├── config/
│   ├── settings.yaml               # defaults (agent, cursor, input, storage, channels)
│   └── permissions.yaml            # per-tool/per-path/per-command rules
├── docs/                           # specs 01–18, CHANGELOG.md, DECISIONS.md, BENCH.md
│   ├── 18_LINK_AND_MIC.md          # LAN protocol, PC microphone and desktop UI
│   ├── PHONE_TEST.md              # real phone acceptance steps
│   ├── 19_TASK_EXECUTION.md        # browser follow-ups, execution, voice and logs
│   ├── PERF_BASELINE.md           # reproducible Windows benchmark and stage measurements
│   ├── EVAL.md                    # golden commands and protected live results
│   ├── 19_FAST_PATH_AND_GROUNDING.md
│   ├── MIC_APP_UPDATE_PROMPT.md     # Android follow-up prompt for the owner
│   └── screens/                   # synthetic PNGs by view and DPI from ui_snap.py
├── data/                           # runtime (gitignored): fultos.db, screenshots/, artifacts/, backups/
├── logs/                           # runtime (gitignored): core.log, mouse.log, shell.log …
├── scripts/
│   ├── install_autostart.py        # Task Scheduler / Run key
│   ├── uninstall_autostart.py
│   ├── build_exe.py                # PyInstaller
│   ├── backup_db.py
│   ├── dev_tool.py                 # run one tool from CLI
│   ├── dev_task.py                 # local task runner used by dev_tool.py
│   ├── mock_phone.py               # Link client CLI, WAV and PNG diagnostics
│   ├── ui_snap.py                  # repeatable settings and pill screenshots
│   ├── bench_desktop.py            # native and optional backend comparison
│   ├── bench_commands.py           # repeat commands through the real channel/worker paths
│   ├── feedback_to_test.py         # review a local task trace as a golden case
│   ├── bench_compiler.py            # measured comparison of configured Fast routes
│   ├── bench_fixtures.py           # benchmark cases and protected desktop fixtures
│   ├── bench_report.py             # summarize measured samples
│   └── setup_models.py             # auto-fill models.json from the live NIM catalog
├── fultos/
│   ├── __init__.py                 # __version__, API_VERSION
│   ├── core/
│   │   ├── app.py                  # wires everything, start/stop
│   │   ├── telegram_commands.py    # core callbacks for the Telegram channel
│   │   ├── checks.py               # --check items (split from app.py at T1.6)
│   │   ├── config.py               # loads yaml + .env (pydantic-settings)
│   │   ├── settings_types.py       # typed application settings sections
│   │   ├── link_settings.py        # validated Link and Voice defaults
│   │   ├── link_runtime.py         # local settings, Link lifecycle and audit wiring
│   │   ├── link_controls.py        # local adapter, port, key mode and firewall actions
│   │   ├── desktop_status.py       # task and connection status sent to the pill
│   │   ├── connection_quality.py   # model API response latency for the desktop pill
│   │   ├── latency.py              # per-task monotonic marks and timing spans
│   │   ├── inbound.py              # shared channel intake and task control
│   │   ├── voice_runtime.py        # PC mic and voice status routing
│   │   ├── providers.py            # provider profiles and Windows credentials
│   │   ├── provider_catalog.py     # model capability and latency checks
│   │   ├── provider_checks.py      # configured profiles and discovery jobs
│   │   ├── logger.py               # per-category loguru sinks
│   │   ├── event_bus.py
│   │   ├── task_manager.py         # create/queue/cancel/pause tasks
│   │   ├── task_control.py         # priority intake and stop generation
│   │   ├── feedback.py             # private owner-reported task traces
│   │   ├── task_results.py         # terminal task and timing persistence
│   │   ├── task_runner.py          # bind the agent loop to the task worker
│   │   ├── resource_locks.py      # shared desktop input, window and browser limits
│   │   ├── lifecycle.py            # single-instance mutex, signals, graceful shutdown
│   │   ├── hotkeys.py              # global kill-switch hotkey
│   │   └── errors.py
│   ├── brain/                      # see 06_AGENT.md and 17_AGENT_INTELLIGENCE.md
│   │   ├── agent_loop.py  context_builder.py  llm_client.py  model_router.py
│   │   ├── planner.py  memory.py  compaction.py  loop_guard.py  verifier.py  verification_checks.py
│   │   ├── task_state.py  orientation.py  reflector.py  loop_steps.py  plan_hooks.py  playbooks.py
│   │   ├── recovery.py  ask_policy.py  loop_outcome.py  simple_tasks.py  media_intent.py
│   │   ├── quick_workflows.py      # verified sequences for recognized requests
│   │   ├── program.py skills.py compiler.py executor.py fast_path.py native_verdicts.py
│   │   ├── provider_race.py
│   │   ├── button_skills.py
│   │   ├── command_skills.py
│   │   ├── control_picker.py
│   │   ├── parallel_plan.py       # run ready program steps under shared locks
│   │   ├── plan_approval.py       # preview required approvals before program execution
│   │   ├── playbooks/  open-app-and-verify.md notepad-write-save.md save-as-dialog.md
│   │   │              explorer-open-folder.md edge-search-and-open.md youtube-play-first-result.md
│   │   │              calculator-basic.md windows-settings-navigate.md
│   │   │              copy-paste-between-apps.md close-app-unsaved-prompt.md
│   │   └── prompts/ (system.md planner.md compiler.md reflector.md verifier.md
│   │                 compaction.md vision_describe.md)
│   ├── security/
│   │   ├── auth.py                 # owner check (telegram id, api token)
│   │   ├── gate.py                 # security.gate(): allow/confirm/deny
│   │   ├── risk_classifier.py      # tool+args → Risk
│   │   ├── permissions.py          # loads permissions.yaml, path/command rules
│   │   ├── confirmation.py         # pending confirmations, timeouts
│   │   ├── kill_switch.py
│   │   ├── audit.py                # writes audit_log
│   │   ├── secrets.py              # keyring + .env access, redaction
│   │   └── injection_guard.py      # marks untrusted content, strips tool-like text
│   ├── tools/
│   │   ├── base.py                 # Tool, ToolResult, Risk, ToolContext
│   │   ├── registry.py             # auto-discovery + execute()
│   │   ├── mouse/      click.py double_click.py right_click.py move.py drag.py scroll.py
│   │   ├── keyboard/   type_text.py press_key.py hotkey.py
│   │   ├── screen/     screenshot.py ocr.py find_text.py find_image.py describe.py watch.py unwatch.py
│   │   ├── windows/    list_windows.py focus_window.py minimize.py maximize.py close_window.py
│   │   │               open_app.py close_app.py list_processes.py kill_process.py ui_tree.py ui_click.py
│   │   │               notepad_write.py open_settings.py
│   │   ├── shell/      run_command.py run_script.py start_background.py stop_background.py
│   │   ├── files/      list_dir.py read_file.py write_file.py move_file.py copy_file.py
│   │   │               delete_file.py search_files.py zip_files.py
│   │   ├── system/     volume.py brightness.py clipboard_get.py clipboard_set.py notify.py
│   │   │               lock_screen.py power.py system_info.py
│   │   ├── browser/    open_url.py web_search.py play_youtube.py youtube_control.py scroll_page.py
│   │   │               _player.py _navigation.py download_file.py
│   │   ├── memory/     remember.py recall.py forget.py
│   │   ├── windows/    press_control.py calculate.py save_note.py _start_launch.py
│   │   ├── schedule/   add_schedule.py list_schedules.py remove_schedule.py
│   │   ├── desktop/    __init__.py _common.py _actions.py snapshot.py find.py get.py click.py set_value.py
│   │   │               act.py wait.py open_surface.py notifications.py
│   │   └── meta/       ask_user.py wait.py done.py load_tools.py plan_update.py replan.py
│   ├── drivers/
│   │   ├── ui/                     # desktop event and UI grounding utilities
│   │   │   ├── __init__.py
│   │   │   ├── events.py index.py matching.py action.py marks.py
│   │   │   └── calculator.py
│   │   ├── browser/    __init__.py edge_cdp.py media.py
│   │   ├── input/      base.py uia_driver.py postmsg_driver.py sendinput_driver.py selector.py user_activity.py
│   │   ├── screen/     capture.py monitors.py diff.py ocr_engine.py
│   │   ├── windows/    win_api.py win_state.py uia_walk.py processes.py speech.py start_menu.py edge.py youtube.py known_folders.py open_paths.py
│   │   │               edge_tabs.py edge_tab_input.py youtube_sidebar.py edge_scroll.py
│   │   │               builtin_apps.py notepad_editor.py app_index.py
│   │   ├── desktop/    __init__.py agent_desktop.py envelope.py refs.py
│   │   └── shell/      powershell.py cmd.py
│   ├── cursor/
│   │   ├── overlay_client.py       # spawns/controls the overlay child process
│   │   ├── overlay_process.py      # PySide6 transparent click-through window
│   │   ├── status_pill.py          # desktop status, provider settings and Stop
│   │   ├── pill_position.py        # drag grip and local monitor position
│   │   ├── provider_dialog.py      # edit profiles and select models by role
│   │   ├── pill_link.py            # pairing control and local UI privacy
│   │   ├── pill_host.py            # assemble local controls and handle overlay messages
│   │   ├── painter.py              # SVG load + state painting (02 §2)
│   │   ├── animator.py             # easing, bezier, ripple
│   │   └── cursor_state.py
│   ├── link/                       # opt-in LAN WebSocket on its own listener
│   │   ├── __init__.py
│   │   ├── protocol.py auth.py session.py server.py netinfo.py
│   │   ├── pairing.py              # validated local pairing URI
│   │   ├── screen_stream.py        # capture, compression, pressure and frame metrics
│   │   ├── view.py                 # viewing lifecycle and local privacy acknowledgement
│   │   ├── bridge.py               # Link messages and task events
│   │   ├── audio_receiver.py       # recording input validation and end metrics
│   │   ├── transcription.py        # Link voice timing, results and terminal status
│   │   ├── phone_status.py         # rate-limited phone status and terminal idle updates
│   │   └── firewall.py             # owner-initiated Windows firewall action
│   ├── ui/
│   │   ├── __init__.py  theme.py  pill_widgets.py  form.py
│   │   ├── qr_code.py  pairing_card.py
│   │   └── settings_window.py  models_page.py  link_page.py  voice_page.py
│   │       screen_page.py  appearance_page.py  about_page.py  model_editor.py
│   ├── channels/
│   │   ├── base.py                 # Channel ABC: start(), stop(), send(OutboundEvent)
│   │   ├── telegram/   bot.py handlers.py notifier.py auth.py formatter.py confirm_buttons.py
│   │   │               media.py polling.py
│   │   └── voice/      audio_in.py stt.py cloud_asr.py vad.py mic_pc.py mic_stream.py tts.py
│   │                   spoken_progress.py
│   │                   wake_word.py voice_channel.py
│   ├── api/
│   │   ├── server.py  schemas.py  deps.py
│   │   └── routes/     status.py tasks.py control.py tools.py confirm.py memory.py
│   │                   schedules.py watchers.py screen.py logs.py config.py ws.py
│   ├── scheduler/      scheduler.py watcher_runner.py
│   ├── mcp/            client.py server.py bridge.py
│   ├── integrations/   nvidia_nim.py openai_compat.py tool_calls.py edge_tts_provider.py
│   │                   fast_options.py
│   │                   whisper_local.py whisper_commands.py telegram_files.py
│   ├── storage/
│   │   ├── db.py  migrations/001_init.sql  migrations/002_task_plans.sql
│   │   │         migrations/003_task_latency.sql
│   │   │         migrations/004_intent_cache.sql
│   │   └── repositories/ tasks_repo.py steps_repo.py messages_repo.py memories_repo.py
│   │                     confirmations_repo.py audit_repo.py schedules_repo.py
│   │                     watchers_repo.py settings_repo.py tool_stats_repo.py task_plans_repo.py
│   │                     perf_repo.py
│   │                     intent_cache_repo.py
│   ├── tray/           tray.py
│   └── utils/          paths.py time.py text.py retry.py image.py winutil.py
└── tests/
    ├── commands/       golden_commands.yaml test_golden_commands.py
    ├── conftest.py     fakes/ (fake_llm.py fake_driver.py fake_overlay.py fake_cursor.py fake_agent_desktop.py)
    ├── unit/           tools/<category>/test_<feature>.py, security/, brain/, storage/, channels/, drivers/, cursor/
    │                    brain/test_orientation.py  brain/test_planner.py  brain/test_verifier.py
    │                    brain/test_reflector.py  brain/test_playbooks.py  brain/test_simple_tasks.py
    │                    tools/browser/test_edge.py test_play_youtube.py test_scroll_page.py
    │                    drivers/windows/test_youtube.py cursor/test_status_pill.py
    │                    drivers/windows/test_open_paths.py
    │                    drivers/windows/test_app_index.py
    │                    tools/windows/test_open_app_reuse.py
    │                    drivers/desktop/test_adapter.py
    │                    tools/desktop/test_read_only.py test_actions.py
    │                    test_model_config.py
    │                    link/test_link_{protocol,auth,session,server,screen_stream,netinfo,firewall}.py
    │                    link/test_link_pairing.py  ui/test_pairing_card.py
    │                    brain/test_media_intent.py  drivers/windows/test_edge_tabs.py
    │                    tools/browser/test_youtube_control.py  test_log_retention.py
    │                    brain/test_quick_workflows.py
    │                    core/test_provider_catalog.py
    │                    tools/windows/test_quick_apps.py  core/test_connection_quality.py
    │                    channels/voice/test_tts.py
    │                    core/test_latency.py
    │                    brain/test_fast_path.py brain/test_provider_race.py
    │                    core/test_resource_locks.py  drivers/ui/test_grounding.py
    │                    core/test_desktop_status.py
    │                    channels/voice/test_{audio_in,stt,vad,mic_pc,mic_stream}.py
    │                    core/test_{link_settings,link_runtime,inbound}.py  ui/test_{pill,settings}.py
    ├── integration/    test_notepad_flow.py test_telegram_flow.py test_telegram_plan.py test_api.py
    │                    test_link_voice.py
    │                    test_link_audio.py
    │                    test_execution_recovery.py
    ├── agent/           test_scenarios.py + scenarios/*.yaml (14 §4 task scripts)
    │                    plan_notepad.yaml recover_from_denied.yaml no_ask_on_obvious.yaml
    └── security/       test_blocklist.py test_injection.py test_auth.py
```

## Naming rules
- Tool name = `<folder>.<file stem>` → `tools/mouse/click.py` = `mouse.click`. Registry enforces this match.
- Test file mirrors source path. Log file = category name (`mouse.log`).
- Config keys in `settings.yaml` mirror folder names (`cursor:`, `input:`, `agent:` …).
- Python: snake_case files, PascalCase classes, type hints everywhere, async by default for I/O.

## "Where do I look when X breaks?" quick map
| Symptom | Open |
|---|---|
| Click lands in wrong place | `tools/mouse/click.py`, `drivers/screen/monitors.py` (DPI) |
| Cursor overlay missing/jerky | `cursor/overlay_process.py`, `cursor/animator.py` |
| Bot doesn't reply | `channels/telegram/handlers.py`, `security/auth.py` |
| Confirmation buttons dead | `channels/telegram/confirm_buttons.py`, `security/confirmation.py` |
| Command blocked wrongly | `security/risk_classifier.py`, `config/permissions.yaml` |
| Agent loops forever | `brain/loop_guard.py`, `brain/prompts/system.md` |
| Model errors/timeouts | `brain/llm_client.py`, `models.json` |
| Tool not found | `tools/registry.py`, the tool file import error in `logs/core.log` |
