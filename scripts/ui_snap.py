"""Render synthetic pill and settings states on the Windows Qt platform."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

KEY = "K7QM-92XD-4T8Z"  # Public example in the shared contract.
LINK = {"enabled": True, "key": KEY, "address": "192.168.137.24:8766", "port": 8766,
        "key_mode": "per_start", "adapters": [{"name": "Wi-Fi", "ip": "192.168.137.24"}],
        "monitors": [{"id": 1, "w": 1920, "h": 1080}], "device": "Mock phone"}
VOICE = {"mic_enabled": True, "mic_device": "", "devices": [], "state": "no mic",
         "available": "local", "stt": {"provider": "auto", "language": "auto"},
         "tts": {"progress": True, "language": "hinglish", "gender": "female"},
         "output_status": "Using Microsoft Zira Desktop."}


def demo_models() -> dict:
    return {"models": [
        {"name": title, "model_id": model, "task": role,
         "base_url": "https://api.example.test/v1", "api_key_env": "EXAMPLE_API_KEY"}
        for role, title, model in (
            ("fast", "Desk fast", "example-small"), ("reasoning", "Desk reasoning", "example-chat"),
            ("vision", "Desk vision", "example-vision"),
        )
    ], "routes": {"fast": "Desk fast", "reasoning": "Desk reasoning", "vision": "Desk vision"}}


def render(output: Path, scale: int, *, link_only: bool = False) -> None:
    os.environ["QT_SCALE_FACTOR"] = str(scale / 100)
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from fultos.core import providers
    from fultos.cursor.status_pill import StatusPill
    from fultos.ui.pairing_card import PairingCard
    from fultos.ui.settings_window import SettingsWindow

    providers.read_document = demo_models
    app = QApplication([])
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        settings = QSettings(str(Path(directory) / "qa.ini"), QSettings.Format.IniFormat)
        pill = StatusPill(settings)
        pill.show()
        states = {
            "offline": {"agent": "offline", "telegram": "offline"},
            "ready": {},
            "link-idle": {"link": {**LINK, "device": ""}},
            "viewing": {"link": {**LINK, "viewing": True}, "mic": "phone"},
            "listening": {"mic": "listening", "level": 72},
            "transcribing": {"mic": "transcribing"},
            "working": {"agent": "running", "task": "Opening the Downloads folder", "step": "2/4"},
            "error": {"agent": "error", "telegram": "offline", "mic": "mic unavailable"},
            "collapsed": {},
            "minimized": {"task": "Opening the Downloads folder"},
        }
        for name, values in (() if link_only else states.items()):
            pill.set_status({"agent": "ready", "telegram": "connected", "mic": "no mic",
                             "network": {"quality": "Ultrafast", "latency_ms": 76},
                             "task": "", "step": "", "link": {}, **values})
            if pill.collapsed != (name == "collapsed"):
                pill.toggle_collapsed()
            if pill.minimized != (name == "minimized"):
                pill.toggle_minimized()
            app.processEvents()
            if not pill.grab().save(str(output / f"pill-{name}-{scale}.png")):
                raise OSError(f"Could not save pill state {name}")
        if pill.minimized:
            pill.toggle_minimized()
        window = SettingsWindow(pill)
        window.update_state({"link": LINK, "voice": VOICE})
        window.show()
        for index, (name, _, _) in enumerate(window.pages):
            if link_only and name != "Link":
                continue
            window.select(index)
            app.processEvents()
            if not window.grab().save(str(output / f"settings-{name.lower()}-{scale}.png")):
                raise OSError(f"Could not save Settings page {name}")
        card = PairingCard(pill, pc_name="Demo PC")
        card.show_for({**LINK, "adapters": [*LINK["adapters"],
                                           {"name": "Ethernet", "ip": "10.0.0.20"}]})
        app.processEvents()
        if not card.isVisible() or not card.grab().save(str(output / f"link-qr-{scale}.png")):
            raise OSError("Could not save the pairing card")
        card.close()
        window.close()
        pill.close()
    views = "Link Settings and pairing QR" if link_only else "pill, Settings and pairing QR"
    print(f"Rendered {views} at {scale}%.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("docs/screens"))
    parser.add_argument("--scale", type=int, choices=(100, 125, 150))
    parser.add_argument("--link-only", action="store_true")
    args = parser.parse_args()
    if args.scale:
        render(args.output, args.scale, link_only=args.link_only)
    else:
        flags = ["--link-only"] if args.link_only else []
        for scale in (100, 125, 150):
            command = [sys.executable, str(Path(__file__).resolve()), "--output", str(args.output),
                       "--scale", str(scale), *flags]
            subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
