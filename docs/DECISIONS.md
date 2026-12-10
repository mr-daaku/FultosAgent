# DECISIONS

2026-12-07 I1 — The state block uses a conservative 700 UTF-8 byte cap to stay inside the token budget without a new tokenizer dependency. SQLite triggers update task counters in the same write as plan state.

Record ambiguous-spec decisions here: date — decision — reason.

2026-12-04 — T0.1 re-run although ticked in `09_PROJECT_IMPLEMENTATION.md` and claimed in
`CHANGELOG.md`: the repo contained only `README.md` + `docs/` (no code files existed).
Simplest consistent option: rebuild Phase 0 from T0.1 and keep the original CHANGELOG lines.
2026-12-04 — Runtime uses Python 3.13 (only interpreter on this machine; spec asks 3.11+,
`py` launcher unavailable). No code change; noted per working rule 6.
2026-12-04 — `assets/cursor.svg`, `assets/tray_icon.png`, `assets/sounds/*` left absent:
they are owner-supplied (02_DESIGN §2, 07_FILE_TREE). Fallbacks in code handle missing files.
2026-12-04 — FastAPI port: `config/settings.yaml → api.port` is the settings source of truth;
`.env FULTOS_API_PORT` (08 §4) overrides it when set — resolved at API startup (T1.13).
2026-12-04 — T0.3: `core/logger.py` redacts secrets with its own pattern list (11 §7 subset);
when `security/secrets.py` lands in T1.2 the logger will delegate to `secrets.redact()`.
2026-12-04 — T0.4: timestamps use `datetime.now(UTC).isoformat()` (ISO-8601 UTC per 04 §2)
instead of deprecated `datetime.utcnow()`; helper lives in `utils/time.py::utcnow_iso()`.
2026-12-06 — T0.6/T0.7: `registry.execute` has only an audit stub; `security.gate` +
real audit replace it in T1.2 — BEFORE any production caller exists (brain T1.5,
Telegram T1.6). Nothing tool-running ships ungated; ordering enforced by 09's task order.
2026-12-06 — T0.7: `--check` reports overlay (T1.8) and Telegram (T1.6) as SKIP until
those components exist (08 §7 wants them checked; Phase 0 cannot — noted, not failed).
2026-12-05 — T1.1: live LLM smoke (`python scripts/dev_tool.py --llm-smoke`) cannot pass
while `models.json` still holds the shipped `<model id from provider>` placeholders —
builder must not invent model ids (13 §1). Fake-server tests cover the check meanwhile;
re-run the smoke after the owner fills real ids.
2026-12-05 — T1.1: `.env.example` had been renamed to `.env` by the owner (copy instead
of rename is the documented flow, 08 §3); restored `.env.example` with the exact keys
from 08 §4 so `--check` and tests keep working.
2026-12-06 — T1.4: tools use `class <Tool>Params(BaseModel)` + `Params = <Tool>Params`
and `class X(Tool[<Tool>Params])` instead of the 10 §2 template's same-name `Params`.
Reason: mypy cannot resolve `args: Params` when the class body shadows the `ClassVar`
(`valid-type`), and narrowing `run(args: BaseModel)` without generics trips LSP
(`override`). `Tool` is now `Generic[P]` — same runtime shape, schema, and template
semantics; all future tools follow the `<Tool>Params` pattern.
2026-12-06 — T1.6: the `--check` items moved out of `core/app.py` into the new
`fultos/core/checks.py` (both files would exceed the ~200-line cap otherwise).
Coverage-preserving split: `core/app.py` re-exports `Check` and `run_check`, so
`main.py` and `tests/unit/test_app.py` keep importing from `core.app`.
2026-12-06 — T1.6: busy owner (06 §9). New text is still queued automatically
(FIFO, one worker — simplest correct behaviour) and answered with the exact 06 §9
prompt "Task chal raha hai — queue karun, ya stop karke naya shuru karun?" instead
of an interactive choice; a real choose-queue-or-replace flow would need a
confirmation round-trip that belongs to T1.10.
2026-12-06 — T1.6: e2e check lives at `tests/integration/test_telegram_flow.py`
(14 §1 fake Updates) rather than `tests/unit`: it wires the real TaskManager,
agent loop, gate and registry with only the LLM and the Telegram transport faked.
Added to `docs/07_FILE_TREE.md`; it runs in the suite via the explicit
`tests/integration` argument (the DoD command still covers unit/security/agent).
2026-12-06 — live bugfix (owner's `python main.py --debug`): gate deny-list path
scanning now applies only to PATH-BEARING args (`gate.PATH_PARAMS`: path, file,
cwd, command, script, … plus any `*_path`/`*_dir` key). Before, every string arg
was scanned, so `meta.ask_user` with a question that merely *mentioned*
`C:\Windows\System32` was denied ("path on deny-list") — prose is not a path.
Deny-list enforcement for real path params and shell commands is unchanged
(tests in tests/security cover both sides).
2026-12-06 — live bugfix: `drivers/windows/win_api.py` now declares x64
argtypes/restype for its user32 calls and wraps EnumWindows callbacks in a
logged try/except (`_enum_windows`). Without prototypes ctypes passed HWND as a
32-bit int, handles were truncated and `list_windows()` returned 0 windows on a
busy desktop; a raising callback was silently swallowed by ctypes and ended the
enumeration. Live check: `list_windows()` returns the real titled windows again.
2026-12-06 — owner filled `models.json` (8 real model ids, via their new
`scripts/setup_models.py`) → the two tests that asserted the shipped placeholder
content are now content-agnostic (roles present, no placeholders, `provider/model`
form). Their `setup_models.py` was lint-fixed (line lengths only) and added to
`docs/07_FILE_TREE.md`; their `bot._out_edit` MarkdownV2-escaping fix was kept.
2026-12-06 — T1.8 overlay: painting/SVG-loading split into `cursor/painter.py`
(09 T1.8 names four files; the fifth keeps both files under the 200-line cap
and is listed in 07_FILE_TREE). Design choices: the CLIENT computes glide `ms`
from `cursor.speed` + distance (the process just animates what it is told); a
`click` command jumps the cursor instantly + ripples (tools send `move` first
when they want a visible glide — that is how 05 §4 pairs the two commands);
crash policy = restart a child that died AFTER `ready` up to 3× (1 s apart),
then disable the overlay permanently and keep the agent running (03 §4), while
a child that never reports `ready` fails once with no restart loop (avoids
respawn storms). `dev_tool cursor <op> …` gained an optional `ms` third arg
(`cursor move 500 500 800`) so a slow glide can be watched — the default
`speed: fast` is 40 ms (near-instant) per 02 §2. Note: an apparent duplicate
`input:` block in `config/settings.yaml` was a grep-context display artifact —
file left untouched.
2026-12-06 — T1.9 tools: (1) "each moves the overlay first" is implemented as
`tools/base.show_intent(ctx, x, y)` — it no-ops when `ctx.cursor` is None and
swallows overlay errors, so a dead overlay can never fail the actual action
(03 §4 degrade). (2) Risk choices per 11 §3: focus/minimize/maximize LOW,
close_window MEDIUM (WM_CLOSE may prompt to save — the agent answers the
dialog, it never kills), open_app/ui_click MEDIUM, close_app HIGH (confirm →
works fully once T1.10 replaces the stub), ui_tree SAFE. (3) `open_app` uses
`os.startfile` (ShellExecute: bare names, paths, docs, URLs — no shell string
to inject) and its arg is named `app_path` so the gate's path deny-list suffix
rule scans it automatically; `args` only attach when app_path is a real file.
(4) `close_app` reports pids that decline WM_CLOSE as `survivors` instead of
escalating to a kill — `windows.kill_process` stays a separate explicit tool.
(5) `ui_tree`/`ui_click` share `drivers/windows/uia_walk.py` (09 lists them as
tools; the walker is a driver so both tools stay ≤200 lines and the BFS limit
(depth 3/100 rows default) keeps trees LLM-sized). (6) `selector.perform`
gained positional `args=` because `hotkey(*keys)` cannot be kwargs.
(7) Overlay lifecycle: FultosApp now starts/stops OverlayClient when
`cursor.enabled` (03 §4) and passes it to TaskManager → ToolContext.cursor;
`--check overlay` is a real check now (imports + owner svg) instead of SKIP.

2026-12-07 I2 — Orientation initializes UI Automation in a worker thread and hashes
32×18 grayscale pixels in memory. The loop puts a fresh state block in each outgoing
request. The compact UI outline contains roles and redacted names only.

2026-12-07 I3 — The 25-second planning budget is shared by model fallbacks and JSON
repair. Providers that accept JSON mode return a structured object. On the local
configuration both reasoning entries timed out, then `fast-main` returned a valid plan.

2026-12-07 I4 — The verifier checks file and clipboard reads through the same gate as
executor tools. An open Save As dialog is intermediate progress on a file check.
Incomplete objective checks keep the task open, and screen sharing controls vision checks.

2026-12-07 I5 — Recovery tracks attempts and unchanged screens per active step. It
can suggest skipping optional work. Objective checks remain required. The loop
remembers denied argument sets for the task and reports an unresolved denial.

2026-12-07 I8 — Use the Windows known-folder API for standalone Downloads requests,
then verify the visible Explorer title. Edge uses its registered executable when
available. Auto keyboard input uses the real focused control after UIA declines.
Posted keys could report success on Windows without reaching modern app controls.

The PC run logged `Explorer title is "Downloads"`, `YouTube search results title
is visible in Microsoft Edge`, and one T1.10 gate denial with its scratch file
intact. The Notepad editor displayed `hello` but the Save As check reported a
missing file. The Calculator run stopped before reading `84`. The process loss
run reused a Notepad instance, so the test could not terminate a test-owned
process. The missing-window recovery path is covered by a test. All playbooks
retain their unverified labels pending successful use of the complete procedures.

2026-12-07 D1 — Resolve the npm shim to its package entry point and invoke Node
directly. A command shell cannot safely forward arbitrary ref and text arguments.
The security log records the selected entry point fingerprint as colon-separated
SHA-256 bytes. Auto mode keeps native tools selected until the benchmark passes.

2026-12-07 D2 — A task only advertises desktop tools when the probed backend is
available. With screen sharing off, accessibility rows expose only the role,
redacted name, and ref. Ref caches stay per task. After a retryable stale-ref
error, the model receives the refreshed snapshot and chooses a new ref.

2026-12-07 D3 discovery — Installed agent-desktop 1.4.0 on Windows. Its default
output is a JSON envelope with `version: "2.7"`. Window IDs use `w-<hwnd>`.
`snapshot --include-bounds` returns a nested `data.tree`. Element and window
`bounds` contain `x`, `y`, `width`, and `height`. Find results use `ref_id`.
An isolated state directory restricted to the current user, SYSTEM, and
Administrators allowed the live read. The default state path returned
`PERM_DENIED` from its private-file ACL check. The read-only wrapper accepts
the nested tree, its `ref_id` values, and native window IDs. `get` and `wait`
still need a successful live check against the installed binary.

2026-12-07 Window reuse — The open tool matches named apps by executable identity
and Explorer folders by their exact path. It focuses a matching window. The
registered Edge executable opens new destinations in the running browser, and
a matching visible page is reused. Live VS Code and a second Notepad request
both reported `Focused existing window`.

2026-12-07 T1.11a — Use Chromium UI Automation for YouTube result clicks and
Edge page scrolling. It exposes an exact watch link, the player timeline, and
the document's vertical scroll position. Use SendInput if auto mode needs
physical input. The playhead check excludes pre-roll ads. Standalone playback
and explicit Edge or YouTube scrolling use one gated tool call without a model.

2026-12-07 T1.12a — Store the desktop pill position in per-user Qt settings.
Clamp moves to the current monitor's work area and use primary-screen placement
when the saved monitor is unavailable. Stop takes the existing shutdown path
and marks active and queued tasks as cancelled before closing the database.

2026-12-08 L3 — Decode the bounded 16 kHz WAV to float PCM with NumPy before
calling Whisper. The Python 3.13 wheels install, but faster-whisper 1.2.1 passes
an obsolete keyword to PyAV 19 when decoding WAV directly. Use at most four CPU
threads for local transcription. Reserve an unset ASR route in `models.json`
until a transcription model is configured.

2026-12-09 F2 — Budget 28 seconds for all STT routes combined so the phone has
time to receive `TIMEOUT` and idle within 30 seconds. Native Whisper inference
can outlive its await. Keep only one local inference running and avoid submitting
its expired result. A working route with no speech yields `NO_SPEECH`. Exhausted
routes yield `NO_PROVIDER` with sanitized diagnostics and desktop setup guidance.

2026-12-09 F3 — Use the bound LAN address first and list the other discovered
LAN addresses as fallback hints. The listener still binds one selected interface.
Refresh an open QR on a same-key address change without renewing its timer.
When a rebind or regeneration rotates the key, close the card and use the new
endpoint and key on the next open.

2026-12-09 G1–G3 — Keep up to 32 verified tab visits in the running worker.
Recheck the Edge tab and address bar before sending browser input. A trailing
report-only step uses prior tool observations. Active steps need their own
evidence. Short local voice commands reuse one Whisper encoder pass. Longer
clips and uncertain recognitions use the standard decoder.

2026-12-09 H1–H4 — Use local two-step plans for the recurring YouTube and Windows
requests. Reuse a matching, recently verified YouTube video when its timer is
still moving. Write to an empty Notepad editor through UI Automation where
supported and read the contents back. Rank verified models by response time
when a role is Automatic. Keep credentials scoped to their tested endpoints.
Measure pill connection quality with an unauthenticated probe to the Fast API.
Use installed Windows voices for speech. A missing Hindi voice falls back to
Hinglish announcements.

2026-12-10 W4 — Keep Playwright opt-in so existing Edge tabs stay in use by
default. Agent Desktop 1.4.0 exposes CLI envelope v2.7 with individual action
subcommands. Its status reports accessibility granted and state-root privacy
PERM_DENIED because the DACL includes an untrusted principal. A fresh temporary
state directory inherited the same restriction. Keep native UIA active. The
installed CLI could not provide a snapshot to confirm a bounds field.
