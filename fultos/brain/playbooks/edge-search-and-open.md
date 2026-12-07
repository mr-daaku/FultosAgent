---
name: edge-search-and-open
triggers: [edge, search, website, browser, url]
apps: [msedge.exe]
verified: false
---
## Steps
1. For a URL use browser.open_url. For a search use browser.web_search with query and site; use youtube for videos.
2. Verify the result in Microsoft Edge by its foreground title, address bar, or UI tree.
3. Use a visible link from a fresh UI tree if the owner asks to open a result.
## Pitfalls
- Starting Edge is not evidence of the correct page. Give search results time to load.
