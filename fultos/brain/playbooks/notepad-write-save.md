---
name: notepad-write-save
triggers: [notepad, text file, likho, save file, .txt]
apps: [notepad.exe]
verified: false
---
## Steps
Use three plan outcomes: app open, new editor containing the requested text, and saved file containing the exact text. The blank editor is an intermediate action.
1. Open Notepad with windows.open_app app_path="Notepad". Verify the foreground title and use Ctrl+N if an existing tab has content.
2. Type the requested text with keyboard.type_text. Check it is visible in the editor.
3. Use Ctrl+S, enter the complete requested path in the Save As filename field and press Enter. Verify the saved file and its contents.
## Pitfalls
- Never replace an existing file without authorization. Resolve Documents before typing the save path.
- Save As can stay open for several calls. Finish the dialog before checking for the file.
