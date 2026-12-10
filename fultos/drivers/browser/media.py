"""Use the verified isolated browser's DOM for media and scroll actions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fultos.core import latency
from fultos.drivers.windows import edge, youtube

if TYPE_CHECKING:
    from playwright.async_api import Locator, Page

_VIDEO = "video.html5-main-video"
_CONTENT = "ytd-video-renderer a#video-title[href*='/watch?v=']"
_RECOMMENDATIONS = (
    "#secondary a#thumbnail[href*='/watch?v='],"
    "#secondary yt-lockup-view-model a[href*='/watch?v=']"
)


async def play(page: Page, *, search: bool) -> dict[str, Any]:
    if not edge.is_youtube(page.url):
        raise RuntimeError("A YouTube page is required.")
    if search:
        with latency.measure("app_load", "YouTube search results"):
            await _select(page, page.locator(_CONTENT), "")
    return await _playing(page)


async def control(page: Page, action: str) -> dict[str, Any]:
    current = youtube.video_id(page.url)
    if not current or not edge.is_youtube(page.url):
        raise RuntimeError("Open a YouTube video in Edge first.")
    if action == "next":
        with latency.measure("app_load", "YouTube recommendation"):
            await _select(page, page.locator(_RECOMMENDATIONS), current)
        return await _playing(page)
    player = page.locator(_VIDEO).first
    await player.evaluate("(video) => { video.pause(); }", timeout=2000)
    if await player.evaluate("video => video.paused", timeout=2000):
        return {"video_id": current, "paused": True}
    raise RuntimeError("YouTube did not stay paused.")


async def _select(page: Page, links: Locator, previous: str) -> None:
    await links.first.wait_for(state="visible", timeout=4000)
    from urllib.parse import urljoin

    for index in range(min(await links.count(), 12)):
        link = links.nth(index)
        href = await link.get_attribute("href", timeout=1000)
        if href and (video := youtube.video_id(urljoin(page.url, href))) and video != previous:
            await link.click(timeout=2500)
            await page.wait_for_url(f"**/watch?v={video}*", timeout=5000)
            if edge.is_youtube(page.url) and youtube.video_id(page.url) == video:
                return
            break
    raise RuntimeError("No matching YouTube video could be opened.")


async def _playing(page: Page) -> dict[str, Any]:
    video = youtube.video_id(page.url)
    if not video:
        raise RuntimeError("Edge is not displaying a YouTube video.")
    player = page.locator(_VIDEO).first
    with latency.measure("app_load", "YouTube player"):
        await player.wait_for(state="attached", timeout=5000)
        await page.wait_for_function(
            """() => { const v = document.querySelector('video.html5-main-video');
            return v && v.readyState >= 2 &&
                !document.querySelector('#movie_player.ad-showing'); }""",
            timeout=5000,
        )
    await player.evaluate("(v) => { if (v.paused) v.play().catch(() => {}); }", timeout=1500)
    first = await player.evaluate("v => v.currentTime", timeout=1500)
    await page.wait_for_function(
        """start => { const v = document.querySelector('video.html5-main-video');
        return v && !v.paused && v.currentTime > start + 0.08; }""", arg=first, timeout=2000,
    )
    last = await player.evaluate("v => v.currentTime", timeout=1000)
    if youtube.video_id(page.url) != video:
        raise RuntimeError("YouTube changed videos during playback verification.")
    return {"video_id": video, "position_from_s": first, "position_to_s": last, "via": "cdp"}


async def scroll(page: Page, amount: int) -> dict[str, Any]:
    start = await page.evaluate("() => window.scrollY")
    await page.evaluate("(pages) => window.scrollBy(0, pages * window.innerHeight)", amount)
    end = await page.evaluate("() => window.scrollY")
    if (end - start) * amount <= 0:
        raise RuntimeError("The page did not scroll further in that direction.")
    return {"delta_pixels": end - start, "via": "cdp"}
