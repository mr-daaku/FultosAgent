"""Forward local task and channel state to the status pill."""

from __future__ import annotations

from time import monotonic_ns

from fultos.core.event_bus import Event, EventBus
from fultos.cursor.overlay_client import OverlayClient
from fultos.security.secrets import redact


class DesktopStatus:
    def __init__(self, overlay: OverlayClient, bus: EventBus) -> None:
        self.overlay = overlay
        self.mic_baseline = "off"
        self.task_id: str | None = None
        for kind in ("task.started", "task.progress", "task.finished", "task.failed",
                     "channel.status", "voice.state", "voice.baseline", "voice.transcript",
                     "agent.paused", "agent.resumed"):
            bus.subscribe(kind, self.handle)

    def handle(self, event: Event) -> None:
        if event.type == "channel.status" and event.data.get("channel") == "telegram":
            self.overlay.set_status(telegram=str(event.data.get("state", "offline")))
        elif event.type == "voice.baseline":
            self.mic_baseline = str(event.data.get("state", "off"))
        elif event.type == "voice.state":
            state = event.data.get("state", "idle")
            self.overlay.set_status(mic=self.mic_baseline if state == "idle" else str(state),
                                    level=event.data.get("level", 0))
        elif event.type == "voice.transcript":
            self.overlay.set_status(transcript=event.data["text"], transcript_seq=monotonic_ns())
        elif event.type == "task.started":
            self.task_id = event.task_id
            title = " ".join(redact(str(event.data.get("title", ""))).split())
            self.overlay.set_status(agent="running", task=title[:180], step="")
        elif event.type == "task.progress" and event.task_id == self.task_id:
            self.overlay.set_status(step=str(event.data.get("position", "")))
        elif event.type in ("agent.paused", "agent.resumed"):
            self.overlay.set_status(agent="paused" if event.type == "agent.paused" else "running")
        elif self.task_id is not None and event.task_id == self.task_id:
            self.task_id = None
            if event.data.get("status") == "cancelled":
                self.overlay.set_status(agent="stopped", task="Task stopped", step="")
            else:
                self.overlay.set_status(agent="ready", task="", step="")
