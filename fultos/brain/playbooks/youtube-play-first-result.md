---
name: youtube-play-first-result
triggers: [youtube, music, song, lofi, play video]
apps: [msedge.exe]
verified: false
---
## Steps
1. Use browser.web_search query=<requested search> site="youtube" or open the requested direct video URL in Edge.
2. Verify the search results in the foreground Edge window. If playback was requested, inspect the UI tree and select a matching video using its current ref or UIA name.
3. Verify the video page and that the player indicates playback. For a search-only task, stop at the verified results.
## Pitfalls
- Skip ads and irrelevant results. A result page alone does not mean the video is playing.
