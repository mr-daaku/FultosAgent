---
name: save-as-dialog
triggers: [save as, save file, save karo, save, documents, .txt]
apps: [notepad.exe]
verified: false
---
## Steps
1. On a new document, call keyboard.hotkey keys=["ctrl","s"] and look for the Save As dialog.
2. Verify the filename field is focused or target it using its UI tree. Enter the absolute path and press Enter.
3. Verify the dialog closed and the file exists. Use file_contains to confirm the requested exact text.
## Pitfalls
- Confirm the destination does not exist before saving a new file. Cancel an unexpected overwrite prompt.
- Windows may append a file extension if none is given.
