# 16 — DESKTOP BACKEND (optional `agent-desktop` integration)

Upstream: https://github.com/vercel-labs/agent-desktop (Apache-2.0, Rust CLI, npm package `agent-desktop`, docs at agent-browser.dev/desktop). It is NOT an agent — it has no model or loop. It gives "hands + eyes" through the OS accessibility tree (Windows: UI Automation). FultosAgent keeps its own brain (docs 06/17), its own overlay cursor (`assets/cursor.svg`), its own gate and Telegram channel.

## 1. What it adds on top of what we already have
| Today (v0.2.2) | With agent-desktop |
|---|---|
| `windows.ui_tree` = BFS walk, depth 3 / 100 rows, automation_id/name lookup | `snapshot` JSON with a **ref per actionable element**, interactive-only mode (`-i`), `--skeleton` map then drill into one region (`--root`), `--compact`, window ids |
| click by coordinates or automation_id | `click @<snapshot>:e8` semantic UIA call (no pointer movement, background-safe); stale/ambiguous refs return typed errors |
| `meta.wait` + guessing | `wait` with predicates (element/text/window) |
| nothing for system surfaces | `open-system-surface` (start-menu, taskbar, system-tray, action-center), notifications list/dismiss |
| ad-hoc errors | JSON envelope `{version, ok, command, data, error{code, message, details, disposition.retry}}` |
Expected benefit: fewer LLM steps and less vision use for native apps with good accessibility trees (Notepad, Explorer, Settings, Calculator, Office, most Win32/WinUI). **Not** a guaranteed speed-up per command: each call spawns a process and walks the UIA tree. Vendor token-savings claims are unverified — we measure ourselves (§9).

## 2. Known limits (read before relying on it)
- Windows is the newest adapter; its docs say behaviour was checked against code/tests, not run for the docs. Treat as beta on Windows.
- Binary is **unsigned**: SmartScreen/antivirus/Smart App Control may block or quarantine it. Owner must allow it (setup §8).
- Headless (semantic) works for ref actions like click/toggle/select/set-value/scroll. **`type`, `right-click`, `double-click`, `triple-click`, `focus`, real mouse moves need `--headed`** (SendInput, moves the real cursor). A capability never authorizes `--headed`; only explicit owner intent does (§5).
- Elevated (admin) windows can be read, but input needs an elevated agent (UIPI).
- Electron/Chromium/custom-drawn/game UIs often have thin trees → fall back to Fultos native tools + screenshot/vision. Web page contents: use Edge + `browser.*` tools.
- Its own `cursor-overlay` is a second, separate cursor. **Do not enable it** — Fultos already draws the owner's SVG cursor.

## 3. Architecture (keeps layering from 03 §3)
```
tools/desktop/<feature>.py ──► drivers/desktop/agent_desktop.py ──► subprocess `agent-desktop …`
                                  │  envelope.py (parse/validate)   refs.py (snapshot cache)
overlay: tools call show_intent()/point_before_click() with element center when available
```
Files (one responsibility each, ≤ 200 lines):
```
fultos/drivers/desktop/__init__.py
fultos/drivers/desktop/agent_desktop.py   # AgentDesktop.run(argv, stdin=None, timeout) → Envelope; discovery; version check
fultos/drivers/desktop/envelope.py        # pydantic Envelope/ErrorInfo, code→advice map (STALE_REF, AMBIGUOUS_TARGET, POLICY_DENIED, PERM_DENIED, INVALID_ARGS)
fultos/drivers/desktop/refs.py            # per-task last snapshot_id, ref validity, auto re-snapshot once on STALE_REF
fultos/tools/desktop/{snapshot,find,get,click,set_value,act,wait,open_surface,notifications}.py
tests/fakes/fake_agent_desktop.py         # tiny python script emitting canned envelopes (used as `desktop.binary` in tests)
tests/unit/drivers/desktop/*  tests/unit/tools/desktop/*
scripts/bench_desktop.py                  # §9
```
- **Never** `shell=True`. Call `asyncio.create_subprocess_exec(binary, *argv)`; refs/text are plain argv items (so PowerShell `@` quoting is irrelevant). Long/private text (`set-value`, `type`, `clipboard-set`) goes via `--stdin`, never argv.
- Parse stdout as exactly one JSON envelope; non-JSON/timeout/exit≠0 → `ToolResult(ok=False, error=…)`, never raise.
- Discovery: `desktop.binary` setting → `shutil.which("agent-desktop")` → `%APPDATA%\npm\agent-desktop.cmd`. `agent-desktop version` + `status` run at startup and in `--check` (`[OK]/[SKIP not installed]/[WARN unsigned or blocked]`).
- Unavailable backend ⇒ all `desktop.*` tools are hidden from the LLM (add to the runtime disabled set used by `_disabled_tools()`), and Fultos falls back to `windows.ui_tree/ui_click`.

## 4. Tools (category `desktop`; names = `desktop.<file>`)
| Tool | Risk | Wraps | Notes |
|---|---|---|---|
| `desktop.snapshot` | SAFE | `snapshot --app X -i [--skeleton] [--compact] [--root @ref] [--window-id N]` | returns tree rows trimmed to `desktop.snapshot_max_rows`; remembers `snapshot_id`; output wrapped as `<untrusted_data source="desktop.snapshot">` |
| `desktop.find` | SAFE | `find` | by role/name text |
| `desktop.get` | SAFE | `get` | read value/text/state of a ref |
| `desktop.click` | MEDIUM | `click @ref` | glide overlay to element center first if bounds exist in JSON; `AMBIGUOUS_TARGET` → return candidate window ids |
| `desktop.set_value` | MEDIUM | `set-value @ref --stdin` | text via stdin; **HIGH** if element role/name looks like password/secret; param named `text` |
| `desktop.act` | MEDIUM | `toggle/check/uncheck/expand/collapse/select/scroll/scroll-to` (enum `action`) | |
| `desktop.wait` | SAFE | `wait …` | timeout ≤ 15 s; used by verifier too |
| `desktop.open_surface` | MEDIUM | `open-system-surface` | start-menu, taskbar, system-tray, action-center |
| `desktop.notifications` | SAFE | `list-notifications` | ~1.2 s per poll on Windows — poll sparingly |
Not wrapped on purpose (Fultos native already does it with the overlay + gate): launch (`windows.open_app`), typing (`keyboard.type_text`), press/hotkey, physical click/drag. Optional later: `desktop.clipboard_*`, `desktop.screenshot`.
Every tool: params model `<Tool>Params`, `TOOL = …`, `timeout_s` ≤ 20, errors as data, retry only when `error.disposition.retry == "safe"`.

## 5. Headed policy & security
- Default `desktop.allow_headed: false`. A tool param `headed: bool` exists only on `desktop.click`/`desktop.act`; `headed=True` raises risk to **HIGH** (confirm) and is refused when `allow_headed` is false.
- Prefer Fultos input drivers for physical input; they already pause when the owner is active.
- All snapshot/get/notification text is **untrusted data** (injection guard) and may contain private content: never forward raw trees to Telegram/logs beyond 2 KB, redact via `security.secrets.redact`, respect `screen.share_with_models` before sending any tree to a hosted model (when false, send only role+name rows, no values).
- Gate path-scan: no path-bearing params here; refs are opaque ids. `desktop.set_value` text is not a path (don't name it `path`).
- Binary integrity: pin `desktop.version` (docs mention 1.0.2); warn if `version` differs; record SHA-256 of the binary in `logs/security.log` at first run.
- Admin/UIPI: if an action returns `PERM_DENIED`/`E_ACCESSDENIED`, tell the owner it's an elevated window — don't try to bypass.

## 6. Using the binary's own guides (version-matched knowledge)
At startup (once per version) run `agent-desktop skills get desktop` and `skills get platform`; cache to `data/cache/agent_desktop_skill_<version>.md`. Inject a ≤ 1200-token digest into the system prompt section "Desktop tool rules" (observe → act on ref → verify; STALE_REF ⇒ re-snapshot; AMBIGUOUS_TARGET ⇒ pass window id; dense apps ⇒ `--skeleton` then `--root`). Never paste the whole guide.

## 7. How the brain should use it (add to `prompts/system.md`, builds on doc 17)
1. App with an accessible UI → `desktop.snapshot` (interactive, compact) → act on refs → verify with a new snapshot/`desktop.wait`.
2. Dense app → skeleton first, then drill down.
3. No refs / thin tree / backend missing → `windows.ui_tree` / keyboard shortcuts → screenshot+vision last.
4. Orientation (doc 17 §5) calls `desktop.snapshot --skeleton` for `depth="ui"` when available.

## 8. Setup (owner)
```powershell
node --version                      # Node.js LTS needed for npm; install from nodejs.org if missing
npm install -g agent-desktop
agent-desktop version
agent-desktop status                # must report UI Automation OK in YOUR interactive session
python main.py --check              # new [desktop] line
```
If SmartScreen/antivirus blocks it: allow `agent-desktop.exe` (path from `where agent-desktop`) — only if you trust the download. Alternative: download the native archive from the GitHub Releases page and set `desktop.binary` to the full path. `.gitignore`: no binary in the repo.

## 9. Config & benchmark
```yaml
desktop:
  backend: auto            # auto | agent_desktop | native   (auto = use it when installed AND bench passed)
  binary: ""               # full path override
  version_pin: ""          # e.g. "1.0.2" (warn on mismatch)
  timeout_s: 20
  snapshot_max_rows: 150
  allow_headed: false
```
`scripts/bench_desktop.py` (run only when the owner says): 5 harmless tasks — Notepad type+save to a temp file, Calculator `12*7`, Explorer open Downloads, Edge open a URL, read the title of the active window — each run once with `desktop.backend=native` and once with `agent_desktop`; record success, LLM steps, wall time, tokens → `docs/BENCH.md` table. Rule: keep `auto` → agent_desktop only if success ≥ native AND median steps lower; otherwise leave `native` default and document why in DECISIONS.

## 10. Alternative considered
`agent-desktop mcp` exposes every command as an MCP tool (`desktop_snapshot`, …). Using our MCP client (Phase 4, docs/12) would need no wrapper, but MCP tools default to HIGH risk, lose per-command risk mapping, hurt tool naming/size, and we would depend on T4.1. Decision: CLI wrapper now; revisit after T4.1.

## 11. Tasks (PHASE 1.5, after the I-tasks of doc 17)
- [ ] **D1** drivers/desktop (envelope, agent_desktop, refs) + fake binary + tests + `--check` line + config + `.gitignore`
- [ ] **D2** `desktop.snapshot`, `desktop.find`, `desktop.get`, `desktop.wait` (read-only first) + untrusted-data wrapping + hidden-when-missing
- [ ] **D3** `desktop.click`, `desktop.set_value`, `desktop.act` (+ overlay glide when bounds exist; discover real JSON on the owner's PC and record field names in DECISIONS)
- [ ] **D4** skills digest cache + system.md "Desktop tool rules" + orientation `depth="ui"` hook
- [ ] **D5** `open_surface`, `notifications`; docs 03/05/07/08/09/13 updated
- [ ] **D6** `scripts/bench_desktop.py` run live with the owner → `docs/BENCH.md` → set `backend` default by the rule in §9
Acceptance: with the binary installed, "Calculator me 12*7" completes via refs with 0 screenshots; with the binary removed the same task still completes via native tools (graceful fallback).
