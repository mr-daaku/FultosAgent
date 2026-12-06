"""T1.3 — drivers/screen/capture: grabs, saves, crop, downscale (03 §6, 13 §1)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from fultos.drivers.screen import capture


def test_grab_full_screen_returns_rgb_image() -> None:
    image = capture.grab()
    assert image.mode == "RGB"
    assert image.width > 100 and image.height > 100


def test_grab_region_crops_to_region() -> None:
    image = capture.grab((0, 0, 120, 80))
    assert (image.width, image.height) == (120, 80)


def test_screen_size_matches_virtual_bounds() -> None:
    from fultos.drivers.screen.monitors import virtual_bounds

    _l, _t, w, h = virtual_bounds()
    assert capture.screen_size() == (w, h)


def test_grab_save_png_and_jpeg(tmp_path: Path) -> None:
    png = capture.grab_save(tmp_path / "shot.png", fmt="PNG")
    jpg = capture.grab_save(tmp_path / "shot.jpg", fmt="JPEG", quality=80)
    assert png.is_file() and jpg.is_file()
    assert Image.open(png).format == "PNG"
    assert Image.open(jpg).format == "JPEG"
    # nested dirs auto-created:
    nested = capture.grab_save(tmp_path / "a" / "b" / "c.png")
    assert nested.is_file()


def test_crop_and_downscale() -> None:
    image = Image.new("RGB", (400, 300), "white")
    cropped = capture.crop(image, (10, 10, 100, 50))
    assert cropped.size == (100, 50)
    small = capture.downscale(Image.new("RGB", (4000, 2000)), max_edge=1280)
    assert max(small.size) == 1280
    assert capture.downscale(small, max_edge=1280) is small  # already small → unchanged
