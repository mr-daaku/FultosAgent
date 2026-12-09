# Follow-up commands and task execution

## Audit

`ToolRegistry` already discovers typed tools, exposes JSON schemas and turns
validation errors, timeouts and exceptions into tool observations. Tools cover
apps and windows, keyboard and mouse, screenshots, file reads, Edge, system
information, shell, planning/meta and optional accessibility operations.

| Tool category | Registered operations |
|---|---|
| browser | `open_url`, `web_search`, `play_youtube`, `youtube_control`, `scroll_page` |
| desktop | `snapshot`, `find`, `get`, `wait` on a working optional backend |
| files, shell | `list_dir`, `read_file`, `run_command` |
| keyboard, mouse | `hotkey`, `press_key`, `type_text`, `click`, `double_click`, `drag`, `move`, `right_click`, `scroll` |
| meta | `ask_user`, `done`, `plan_update`, `replan`, `wait` |
| screen, system | `screenshot`, `clipboard_get`, `system_info` |
| windows | `open_app`, `close_app`, `close_window`, `focus_window`, `list_processes`, `list_windows`, `maximize`, `minimize`, `ui_click`, `ui_tree` |

`planner.py`, `task_state.py`, `agent_loop.py`, `verifier.py` and `recovery.py`
already plan, persist, observe and revise. The finish guard currently protects
steps with a machine check. A step without a machine check can stay pending
when the executor reports success. The state also keeps only the last result.

`simple_tasks.py` recognizes some complete YouTube requests. The examples in
the Telegram log fell through to a model that had neither playback controls
nor prior browser state. Each of the three responses finished with zero tools.
The current browser search opens a new tab for each new query. The scroller
requires an exposed accessibility Scroll pattern before it attempts wheel input.

## Workflow

1. Route a single known command through the same registry and security gate as
   a planned action. Preserve the user's title and strip command words.
2. Use the active or last used YouTube tab for playback follow-ups. Inspect live
   Edge tab identities before selecting a tab. Keep observed URLs and last
   outcomes for agent-used tabs in bounded memory for the running agent.
3. For a complex goal, request a structured plan from the configured reasoning
   model. Run one gated tool per executor iteration and record its arguments,
   observation and verdict. Use explicit step completion for outcomes without
   a machine check. Stop only after required steps finish or the configured
   budget is reached. Default executor budget is 15 iterations.
4. Read and verify the intended effect before advancing. Recover using current
   observations, then revise remaining steps if necessary. Tool denial remains
   enforced. Finish with a verified summary or the remaining work and reason.

## Acceptance

- `song chalao` searches for `song` and starts a result. `BbY WOW song chalao`
  searches for `BbY WOW` in the existing YouTube tab and plays a result. An
  explicit search leaves the results open. `dusra bajao` plays a recommendation
  in the same tab. `stop song` pauses and verifies the player. Scroll down and
  back up with movement verified on an existing page.
- Replay a complex task with an initially wrong tool argument, a corrected
  action and multiple steps. Observe recovered and completed steps in storage.
- Measure recorder-to-transcript and transcript-to-action times using Link with
  short spoken WAVs. Warm the cached local STT model without blocking startup.
- Keep actionable logs, reduce repeated startup and storage chatter, and remove
  obsolete empty artifacts. Review the Android client and supply an update
  prompt for any client-side improvements.

The Windows worker verified playback, next, pause and both scroll directions.
The two-file task reported both observed sentences. Mock-phone audio opened
Notepad and Downloads with 4.132 s and 2.862 s of local STT respectively.
The worker started about 3–4 ms after receiving the transcripts. The Android
client's 20-second guard is covered by the [AI Studio prompt](MIC_APP_UPDATE_PROMPT.md).
