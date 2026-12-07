---
name: explorer-open-folder
triggers: [explorer, folder, downloads, documents, directory]
apps: [explorer.exe]
verified: false
---
## Steps
1. Use files.list_dir with the requested folder path to discover its absolute path. Use the actual requested folder. For Downloads try ~/Downloads.
2. Pass the existing absolute directory as windows.open_app app_path. Check the foreground Explorer title contains the folder name.
3. If the standard Downloads location was redirected, open File Explorer and enter shell:Downloads in its address bar.
## Pitfalls
- An Explorer home window does not verify the requested folder. Check the folder title or breadcrumb.
