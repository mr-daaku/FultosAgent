---
name: open-app-and-verify
triggers: [open app, launch, start, kholo, khol do]
apps: []
verified: false
---
## Steps
1. Inspect the active window and the window list. If the requested app is already open, focus it using its observed window handle.
2. Use windows.open_app with app_path set to the installed app name. Its Start workflow glides the SVG cursor to app controls and waits for a window.
3. Verify the expected window title or process. Use Microsoft Edge for URLs.
## Pitfalls
- A search result is not evidence that the app opened. Wait briefly and recheck.
- Confirm the intended window has focus before sending keys.
