# 17 — AGENT INTELLIGENCE (plan · state · orientation · verify · recover · playbooks)

Problem seen in live runs (v0.2.2): the agent doesn't know HOW to do a multi-step task, loses track of where it is, asks the owner for permission on obvious steps ("Start Menu khol dun?"), and claims progress it didn't verify. Causes: no plan, no persistent task state, no automatic orientation, thin system prompt, tiny `fast` model doing both planning and acting.
This doc extends `06_AGENT.md` (§2 loop, §4 routing, §6 memory, §8 verification). Where they differ, THIS doc wins.
The routing and grounding additions for the optional fast path are in
[19_FAST_PATH_AND_GROUNDING.md](19_FAST_PATH_AND_GROUNDING.md).

## 1. Design in one picture
```
owner text ─► needs_plan? ──no──► (chat reply / single tool)
                │yes
                ▼
        PLANNER (reasoning role, 1 call) ──► Plan[steps+checks]  ──► TaskState
                                                                       │
 each loop step:  ORIENT (no LLM) ─► <task_state> block (rebuilt, not accumulated)
                  ─► EXECUTOR (fast role) picks 1 tool ─► GATE ─► run
                  ─► VERIFIER (cheap checks) ─► verdict appended to tool result
                  ─► TaskState.record(); auto-advance when step check passes
                  ─► 2 fails on a step → REFLECT (reasoning role) → revised step/approach
                  ─► still stuck → ask owner with 2–3 concrete options
```

## 2. Files (one responsibility each, ≤ 200 lines)
```
fultos/brain/task_state.py      # TaskState, PlanStep dataclasses; render() → <task_state> text; (de)serialize
fultos/brain/planner.py         # needs_plan(), make_plan(), revise() — reasoning role, JSON out
fultos/brain/orientation.py     # observe(ctx) → Observation (active window, windows, ui outline) — NO LLM
fultos/brain/verifier.py        # check DSL + run_check(); verdict text for tool results
fultos/brain/reflector.py       # reflect() on repeated failure → alternative approach
fultos/brain/playbooks.py       # load/index/retrieve playbooks by trigger words (top 2, ≤ 1500 tokens)
fultos/brain/playbooks/*.md     # how-to knowledge, one file per app/procedure (§8)
fultos/brain/prompts/planner.md  reflector.md                       # prompts
fultos/tools/meta/plan_update.py  # meta.plan_update(step_id,status,note) SAFE
fultos/tools/meta/replan.py       # meta.replan(reason) SAFE — LLM asks for a fresh plan of the remaining steps
fultos/storage/migrations/002_task_plans.sql + repositories/task_plans_repo.py
fultos/channels/telegram/ …       # plan checklist in progress message + /plan command (§9)
tests/unit/brain/test_{task_state,planner,orientation,verifier,reflector,playbooks}.py
tests/agent/scenarios/{plan_notepad,recover_from_denied,no_ask_on_obvious}.yaml
```
`agent_loop.py` stays the only place that wires these together; if it grows past ~200 lines move helpers to `brain/loop_steps.py`.

## 3. TaskState (what the agent always knows)
```python
@dataclass
class PlanStep:
    id: int; goal: str; how: str = ""            # how = suggested tool + args in words
    check: dict | None = None                    # verifier DSL (§6) or None → LLM judges
    status: Literal["pending","doing","done","failed","skipped"] = "pending"
    attempts: int = 0; note: str = ""

@dataclass
class TaskState:
    goal: str; assumptions: list[str]; steps: list[PlanStep]
    facts: dict[str, str]        # learned: {"notepad_hwnd": "4521", "save_dir": "C:\\Users\\…\\Documents"}
    last_action: str; last_result: str
    replans: int = 0; verify_failures: int = 0
    # helpers: current() → first step not done/skipped; advance(); mark(id,status,note); render()
```
Persisted after every change in `task_plans(task_id, plan_json, state_json, updated_at)` (migration `002_task_plans.sql`; also `tasks.replans`, `tasks.verify_failures` INTEGER DEFAULT 0). Update `docs/04_DATABASE.md`.

### Rendered block (this exact shape; ≤ 700 tokens; REPLACED every step — never piled up in history)
```
<task_state>
GOAL: notepad kholo, "hello" likho, Documents me test.txt save karo
PLAN:
 [x] 1 Open Notepad — done (hwnd 4521)
 [>] 2 Type "hello" in the editor — attempt 1/3
 [ ] 3 Save as test.txt in Documents (ctrl+s → Save As dialog)
 [ ] 4 Verify file exists, report to owner
WHERE I AM: active window = "Untitled - Notepad" (notepad.exe). 3 other windows: Telegram, Edge, Explorer.
LAST: windows.open_app → ok (0.8 s). VERIFY: ok — window "Notepad" appeared.
NEXT: step 2 — focus is in the editor already; keyboard.type_text text="hello".
FACTS: notepad_hwnd=4521
HINTS: (playbook notepad-write-save, verified) …
</task_state>
```
Rules: completed steps collapse to one line; > 12 steps → show current ±3; facts ≤ 10; `NEXT` is computed by the executor's previous reasoning or from `PlanStep.how`.

## 4. Planner (`planner.py`, `prompts/planner.md`)
- `needs_plan(text)`: False for greetings/chit-chat/questions with no PC action (cheap rules: short text, no action verbs; when unsure → True). Single-tool asks ("screenshot bhejo", "time batao") skip planning.
- `make_plan()` → ONE call to role `reasoning` (fallback chain from `models.json`), 25 s timeout, temperature 0.2, JSON only:
```json
{"kind":"task","goal":"…","assumptions":["Documents = C:\\Users\\<me>\\Documents"],
 "steps":[{"id":1,"goal":"Open Notepad","how":"windows.open_app app_path=notepad",
           "check":{"type":"window_title_contains","value":"Notepad"}}],
 "risks":["overwrites existing file"],"clarify":null}
```
  `kind` may also be `chat` (+`reply`) or `clarify` (+`question`; only when an ESSENTIAL detail is missing — never for things the agent can discover itself).
- Planner input: owner text, short registry catalog (`name: one-line description`, only enabled tools), top playbooks (§8), recalled memories, and an `Observation` (§5) so the plan starts from reality (app already open? file already exists?).
- Plan size 2–12 steps, each step = one verifiable outcome. On invalid JSON, retry repair once, then keep an evidence-checked fallback step for actionable requests.
- `revise(state, reason)` re-plans only the remaining steps, keeps `done` steps and `facts`.

## 5. Orientation (`orientation.py`) — "where am I", with ZERO LLM tokens
`observe(ctx, depth="light"|"ui")` returns:
- active window (title, process name, hwnd), up to 8 other visible windows (title only), screen size, owner-active flag;
- `depth="ui"` adds a compact outline of the active window (via `desktop.snapshot --skeleton` when the desktop backend is on, else `windows.ui_tree` depth 2, ≤ 40 rows), only after a UI-changing action or when the previous verify was uncertain;
- a `screen_hash` (downscaled grayscale hash) so the verifier/loop_guard can tell "nothing changed".
All via existing drivers (`win_api`, `win_state`, `uia_walk`, `capture`); wrapped in try/except → returns a partial Observation, never raises. Target < 150 ms for `light`.
Orientation text is data: wrap window titles in `<untrusted_data source="orientation">`.

## 6. Verifier (`verifier.py`) — never trust "ok" blindly
After every tool in `UI_CHANGING = {mouse.*, keyboard.*, windows.open_app/focus/close*/ui_click, desktop.*}`:
1. take `Observation` after (`depth="light"`, plus `"ui"` if the step has a UI check);
2. run the step's `check` (if any) with a short poll (max 3 tries × 400 ms, because windows appear late);
3. return `Verdict(status="ok"|"uncertain"|"failed", reason)` and append `VERIFY: <status> — <reason>` to the tool result the LLM sees.
Check DSL (JSON): `window_title_contains`, `window_exists{process}`, `process_running`, `file_exists`, `file_contains{path,text}`, `text_visible{text}` (UI tree/`desktop.find`), `screen_changed`, `clipboard_contains`, `llm_judge{question}` (last resort, vision role, only when allowed by `screen.share_with_models`).
Failed check → `state.verify_failures += 1`, step attempts += 1. Passed check → step auto-marked `done` and state advances (the LLM may still call `meta.plan_update`).

## 7. Recovery & asking the owner
- Attempt 1 fails → executor retries with the verdict visible. Attempt 2 fails → `reflector.reflect()` (reasoning role): input = state + last 3 results + observation → output `{diagnosis, new_how, switch_tool?, skip_step?}` → written into `PlanStep.how`/`note`. Max 2 reflections per step, max 3 replans per task.
- Gate DENIED → never retry the same call; choose another tool, or if every route is HIGH+, ask the owner ONCE with the exact action ("open_app notepad ko HIGH risk bola — Allow?" once T1.10 buttons exist).
- `meta.ask_user` only when: essential info missing, an irreversible choice, or 3 failures after reflection. The question must offer 2–3 concrete options and say what was already tried. **Do not ask permission for SAFE/LOW/MEDIUM actions — act (the gate protects).**
- Stuck detector (extends `loop_guard`): same `screen_hash` + same step for 3 iterations → force reflect; budget hit → report state ("2/4 steps done: …") and ask whether to continue.

## 8. Playbooks = built-in know-how (`fultos/brain/playbooks/*.md`)
Format:
```
---
name: notepad-write-save
triggers: [notepad, text file, likho, save file, .txt]
apps: [notepad.exe]
verified: false          # set true ONLY after the AI ran it successfully on the owner's PC
---
## Steps
1. windows.open_app app_path="notepad"  → check window_title_contains "Notepad" (wait ≤ 3 s)
2. keyboard.type_text text="…" (focus is already in the editor)
3. keyboard.hotkey ctrl+s → "Save As" dialog appears → type full path in "File name" → press enter
## Pitfalls
- Win11 Notepad may restore old tabs; use ctrl+n for a clean tab if needed.
```
- `playbooks.retrieve(text, apps_open)` scores trigger-word overlap + currently open processes, returns top 2 (≤ 1500 tokens). Unverified playbooks are injected as "UNVERIFIED hint".
- Seed set (write, then verify live one by one): `open-app-and-verify`, `notepad-write-save`, `save-as-dialog`, `explorer-open-folder`, `edge-search-and-open`, `youtube-play-first-result`, `calculator-basic`, `windows-settings-navigate`, `copy-paste-between-apps`, `close-app-unsaved-prompt`.
- Learning loop (T2.2 memory, optional now): after a successful task with ≥ 3 UI steps and 0 reflections, offer `memory.remember kind=procedure` (name + compact steps); recalled with the same retrieval.

## 9. Owner visibility (Telegram)
- `agent.progress_mode: plan` (new value, becomes default): the single progress message is edited into a checklist, rate-limited as before:
  ` notepad likho…\n✅ 1 Open Notepad\n▶ 2 Type "hello"\n⏳ 3 Save as test.txt\n⏳ 4 Verify`
- `/plan` command → current `TaskState.render()` (redacted); `/status` shows `step 2/4`.
- Final message: result + what was verified ("file exists: C:\…\test.txt").

## 10. System prompt rewrite (`prompts/system.md` — replace "How to work")
```
## How to work
1. Read <task_state> every step. Use one native tool call for the current step (marked [>]), then read its observation before choosing the next call. Carry verified results forward. Keep the action purpose short and report outcomes to the owner.
2. Look first: trust WHERE I AM; if unsure call windows.list_windows / desktop.snapshot / windows.ui_tree. Screenshot+vision is the last resort.
3. Prefer, in order: native tools (open_app, files, shell for read-only), UI-tree refs (desktop.* / windows.ui_click), keyboard shortcuts, coordinates (never from memory).
4. Read the tool observation and VERIFY line. Fix a failed or uncertain outcome by inspecting the current state and changing the arguments or approach. A machine check advances the step once it passes. Without a machine check, call meta.plan_update with status `done` and a short note grounded in a successful observation for that step.
5. Don't ask the owner for permission for normal actions — just do them. Ask only when essential info is missing or after 3 failed attempts; offer 2–3 concrete options.
6. Respect a gate denial for that action. Review the remaining permitted work. Use meta.replan when the approach needs to change.
7. Waiting: windows/apps need time → meta.wait 1–2 s then re-check, don't spam.
8. Finish with meta.done(summary) stating what was verified.
```
Keep the existing Security/Untrusted-content/Memory sections.

## 11. Config (`config/settings.yaml`)
```yaml
agent:
  plan: {enabled: true, role: reasoning, max_steps_in_plan: 12, timeout_s: 25}
  orient: {enabled: true}
  verify: {enabled: true, poll_tries: 3, poll_ms: 400}
  recover: {reflect_after_failures: 2, max_reflections_per_step: 2, max_replans: 3, ask_after_failures: 3}
  progress_mode: plan          # off | key_steps | every_step | plan
```
Executor role stays `fast`; escalate the NEXT step's model to `reasoning` when the previous step failed twice (router hook `model_router.pick(..., escalate=True)`).
Note for the owner: `fast-main` is a very small model. If plans are good but execution still slips, try a larger `fast-main` in `models.json` (speed vs accuracy trade-off).

## 12. Tasks (insert as PHASE 1.5 in `09_PROJECT_IMPLEMENTATION.md`, in this order)
- [ ] **I1** TaskState + migration 002 + repo + render tests
- [ ] **I2** orientation.py (+ `agent.orient`) and inject `<task_state>` each step (replace, don't accumulate); loop_guard screen_hash reuse
- [ ] **I3** planner.py + planner.md + `needs_plan` + `meta.plan_update` + `meta.replan`; fall back to no-plan on failure
- [ ] **I4** verifier.py + check DSL + verdict appended to tool results; auto-advance
- [ ] **I5** reflector.py + recovery rules + model escalation + ask-owner policy (no permission-asking for safe actions)
- [ ] **I6** system.md rewrite (§10) + Telegram checklist, `/plan`, `/status` step info
- [ ] **I7** playbooks.py + seed playbooks (unverified) + retrieval into planner and `<task_state>`
- [ ] **I8** live acceptance (below) + verify playbooks used → set `verified: true`; CHANGELOG; docs 04/06/07/09 updated

## 13. Acceptance (run live with `python main.py --debug`, paste logs)
1. "notepad kholo, hello likho, Documents me test.txt save karo" → plan of 3–5 steps, all verified, file exists, ≤ 14 loop steps, **no ask_user**.
2. "calculator me 12*7 karo aur result batao" → "84" read from the UI, not guessed.
3. "Downloads folder kholo" → Explorer window titled Downloads verified.
4. "Edge me youtube pe lofi search karo" → search results page verified by title/tree.
5. A request the gate denies (e.g. delete files, before T1.10) → agent tells the owner clearly, does not loop.
6. Kill Notepad mid-task → agent notices via orientation, re-opens or re-plans (≥ 1 `replans`).
Unit/scenario tests must cover: plan JSON repair + fallback, state block replaced not accumulated and ≤ 700 tokens, verifier retry polling, reflection after 2 failures, gate-denied non-retry, playbook retrieval.
