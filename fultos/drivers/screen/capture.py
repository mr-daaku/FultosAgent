"""drivers/screen/capture.py — fast screen grabs via mss (13 §6: budget ≤ 30 ms).

Grabs return PIL images in physical pixels; JPEG saves use quality 80 with the
long edge capped by `settings.screen.max_image_edge` applied at the call site
(vision path, T1.5+). Screenshots stay local and are auto-purged (11 §7).
"""

from __future__ import annotations

import time
from pathlib import Path

from PIL import Image

from fultos.core.logger import get_logger

log = get_logger("screen")

Region = tuple[int, int, int, int]  # (left, top, width, height)


def grab(region: Region | None = None) -> Image.Image:
    """Capture the full virtual screen (or one region) as an RGB PIL image."""
    import mss  # lazy import: keeps startup fast

    started = time.perf_counter()
    with mss.MSS() as sct:
        box = (
            {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
            if region
            else sct.monitors[0]  # index 0 = union of all displays
        )
        shot = sct.grab(box)
    image = Image.frombytes("RGB", shot.size, shot.rgb)
    elapsed_ms = (time.perf_counter() - started) * 1000
    log.debug(f"grab {image.width}x{image.height} in {elapsed_ms:.0f} ms")
    return image


def screen_size() -> tuple[int, int]:
    """(width, height) of the virtual screen in physical pixels."""
    from fultos.drivers.screen.monitors import virtual_bounds

    _left, _top, width, height = virtual_bounds()
    return (width, height)


def grab_save(
    path: Path, region: Region | None = None, fmt: str = "PNG", quality: int = 80
) -> Path:
    """Capture and save to `path`; creates parent dirs. Returns the path.

    JPEG defaults to quality 80 (13 §1 vision format); PNG is lossless (default).
    """
    image = grab(region)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt.upper() in {"JPG", "JPEG"}:
        image.save(path, format="JPEG", quality=quality)
    else:
        image.save(path, format="PNG")
    log.info(f"saved screenshot: {path} ({image.width}x{image.height}, {fmt.upper()})")
    return path


def crop(image: Image.Image, region: Region) -> Image.Image:
    """Crop by (left, top, width, height) in the image's own pixel space."""
    left, top, width, height = region
    return image.crop((left, top, left + width, top + height))


def downscale(image: Image.Image, max_edge: int = 1280) -> Image.Image:
    """Cap the long edge at `max_edge` px (03 §7: vision input stays small)."""
    longest = max(image.width, image.height)
    if longest <= max_edge:
        return image
    ratio = max_edge / longest
    size = (round(image.width * ratio), round(image.height * ratio))
    return image.resize(size, Image.Resampling.LANCZOS)
