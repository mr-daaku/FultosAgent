# 02 — DESIGN (UX, cursor overlay, interaction design)

Covers everything the owner SEES or FEELS: the agent cursor, tray, Telegram conversation style, voice behavior, logs/notifications. Technical wiring lives in `03_ARCHITECTURE.md`.

## 1. Design principles
1. **Visible but unobtrusive** — the owner must always know when the agent is acting, but it must not block his own work.
2. **Never surprise** — dangerous actions are announced and confirmed.
3. **Short messages** — Telegram replies are brief; details only on request.
4. **Always interruptible** — one command / hotkey stops everything.

## 2. The agent cursor (overlay)
- Source image: `assets/cursor.svg` (owner supplies; replace file, no code change). Fallback: built-in arrow if file missing/invalid.
- Implementation: separate process `fultos/cursor/overlay_process.py` using PySide6 — frameless, transparent, always-on-top, **click-through** window (`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`), covers the full virtual desktop (all monitors).
- Hotspot: `config/settings.yaml → cursor.hotspot: [0, 0]` (the SVG's tip pixel). Size: `cursor.size_px` (default 28).
- States (rendered by `cursor/animator.py`):
  | State | Visual |
  |---|---|
  | `hidden` | not shown (agent idle) |
  | `idle` | cursor parked at last position, 50% opacity, fades out after 5 s |
  | `moving` | eased glide to target (150–400 ms depending on distance, ease-in-out) |
  | `clicking` | scale-down 0.85 + expanding ring ripple at hotspot |
  | `typing` | tiny blinking caret badge next to cursor |
  | `thinking` | subtle pulsing glow |
  | `error` | red flash |
- Label bubble (optional): small pill next to cursor showing current action ("clicking Save"). Toggle: `cursor.show_label`.
- Move speed configurable: `cursor.speed: fast | normal | human`. `fast` = near-instant (default for speed), `human` = curved Bezier path.
- IMPORTANT TRUTH: Windows has ONE system cursor. The "second cursor" is a **visual overlay**; the real action is performed by an input driver (UIA invoke / PostMessage / SendInput). See `03_ARCHITECTURE.md §6`. The overlay always shows where the agent *intends* to act.

## 3. Tray icon
- Library: `pystray`. States: green = idle/online, blue = working, yellow = paused, red = error/kill-switch engaged.
- Menu: Status • Pause/Resume • Stop current task • Open logs folder • Open config • Toggle cursor overlay • Safe mode (read-only) • Restart • Quit.

## 4. Telegram conversation design
- **Owner-only.** Other users get no reply (silent), event logged.
- Task flow:
  1. Owner sends text → bot reacts with 👀 (message reaction) or replies "On it".
  2. Progress (mode `key_steps`): one edited message updated in place ("▶ Opening Chrome… ✔ Searching… ✔").
  3. Finish: "✅ Done — <one-line summary>" (+ screenshot if relevant).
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
- Output: short spoken reply via TTS (only for voice-originated tasks, or when `/voice on`); long answers are sent as Telegram text instead.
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
