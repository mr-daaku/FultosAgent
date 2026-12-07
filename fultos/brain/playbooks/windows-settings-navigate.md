---
name: windows-settings-navigate
triggers: [settings, windows settings, preferences, setting]
apps: [systemsettings.exe]
verified: false
---
## Steps
1. Open Settings using windows.open_app app_path="Settings" and verify it is foreground.
2. Inspect its current tree and use a named result or the Settings search field to reach the requested page.
3. Verify the target section. Only apply settings the owner requested and the gate allows.
## Pitfalls
- Similar search terms can lead to different pages. Verify the heading before changing anything.
