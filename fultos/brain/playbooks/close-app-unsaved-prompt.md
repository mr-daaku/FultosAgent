---
name: close-app-unsaved-prompt
triggers: [close app, close window, unsaved, discard]
apps: [notepad.exe]
verified: false
---
## Steps
1. Find the exact target window from the current window list. Use windows.close_window with its handle.
2. Check whether the window closed or an unsaved changes dialog appeared.
3. If saving or discarding is unresolved, describe the document and offer choices. Confirm the actual closure afterwards.
## Pitfalls
- Do not terminate the process or discard existing changes without the owner's intent.
