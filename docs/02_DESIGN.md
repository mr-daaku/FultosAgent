# 02 — DESIGN (UX, cursor overlay, interaction design)

Covers everything the owner SEES or FEELS: the agent cursor, tray, Telegram conversation style, voice behavior, logs/notifications. Technical wiring lives in `03_ARCHITECTURE.md`.

## 1. Design principles
1. **Visible but unobtrusive** — the owner must always know when the agent is acting, but it must not block his own work.
2. **Never surprise** — dangerous actions are announced and confirmed.
3. **Short messages** — Telegram replies are brief; details only on request.
4. **Always interruptible** — one command / hotkey stops everything.

## 2. The agent cursor (overlay)
- Source image: `assets/cursor.svg` (owner supplies; replace file, no code change). Fallback: built-in arrow if file missing/invalid.
- PySide6 renders the cursor in a small click-through window that follows its position across the desktop.
- The default 48 px SVG is aligned to its tip at `[24, 14]`. Telegram `/cursor on` and `/cursor off` control visibility.
- States (rendered by `cursor/animator.py`):
  | State | Visual |
  |---|---|
  | `hidden` | cursor visibility is off |
  | `idle` | cursor parked at the last position while enabled |
  | `moving` | eased glide to target, 260–660 ms at normal speed depending on distance |
  | `clicking` | scale-down 0.85 + expanding ring ripple at hotspot |
  | `typing` | tiny blinking caret badge next to cursor |
  | `thinking` | subtle pulsing glow |
  | `error` | red flash |
- Label bubble (optional): small pill next to cursor showing current action ("clicking Save"). Toggle: `cursor.show_label`.
- `cursor.speed` accepts `fast`, `normal`, and `human`. All speeds glide. Human uses a curved path.
- A separate glass pill at the top shows the current task, agent state, Telegram connection,
  and mic input state. **+** opens provider and model settings. Drag the grip to place the
  pill anywhere in a monitor's work area. The position is remembered on this PC.
  **Stop** shuts down the agent and cancels active and queued work.
- IMPORTANT TRUTH: Windows has ONE system cursor. The "second cursor" is a **visual overlay**; the real action is performed by an input driver (UIA invoke / PostMessage / SendInput). See `03_ARCHITECTURE.md §6`. The overlay always shows where the agent *intends* to act.

## 3. Tray icon
- Library: `pystray`. States: green = idle/online, blue = working, yellow = paused, red = error/kill-switch engaged.
- Menu: Status • Pause/Resume • Stop current task • Open logs folder • Open config • Toggle cursor overlay • Safe mode (read-only) • Restart • Quit.

## 4. Telegram conversation design
- **Owner-only.** Other users get no reply (silent), event logged.
- Task flow:
  1. Owner sends text → bot reacts with 👀 (message reaction) or replies "On it".
  2. Progress (mode `key_steps`): one edited message updated in place ("▶ Opening Chrome… ✔ Searching… ✔").
  3. Finish: a short status in Telegram and a spoken result on the PC when voice is enabled. Screenshots are saved in `data/screenshots/`.
  4. Failure: "❌ Couldn't finish: <reason>. Want me to retry / try differently?" with inline buttons.
- **Confirmation card** for HIGH/CRITICAL actions:
  ```
  ⚠️ Confirm action
  Tool: shell.run_command
  Command: Remove-Item C:\Users\X\Downloads\* -Recurse
  Risk: HIGH
  [✅ Allow once] [✅ Allow for this task] [❌ Deny]
  ```
  Auto-denies after `security.confirm_timeout_s` (default 120).
- Commands: `/start /help /status /stop /pause /resume /screenshot /tasks /history /mode /verbose /voice /memory /schedule`.
- Photos sent by owner are passed to the vision model as task context.
- Language: replies in the language the owner used (Hinglish/Hindi/English). System prompt enforces "short, casual, practical".

## 5. Voice design (Phase 3 — build interfaces now, implementation later)
- Input modes: (a) Telegram voice note → STT → same pipeline as text; (b) live mic with wake word "Hey Fultos" (configurable).
- Output: short task results are spoken on the PC with Windows speech. Toggle this from Telegram with `/voice on` and `/voice off`.
- Barge-in: wake word or hotkey interrupts speech.
- Earcons (tiny sounds in `assets/sounds/`): listening, done, error.

## 6. Notifications & logs UX
- Windows toast only for: agent started/stopped, confirmation needed locally, fatal error.
- Logs readable by humans: `logs/<category>.log` with `time | level | tool | message` (see `15_DEBUGGING.md`).

## 7. Accessibility / ergonomics
- Global hotkey **Ctrl+Alt+Shift+K** = kill switch (stop task, hide cursor, pause agent). Configurable.
- If the owner moves the real mouse/presses keys while agent uses `real` input driver → agent pauses that action up to 2 s and resumes (never fights the owner).
- Multi-monitor and DPI scaling supported (coordinates are physical pixels; see architecture).

## 8. Visual style (for any future UI)
Dark theme, rounded 12px corners, accent color `#7C5CFF`, monospace for logs, system font for UI.
