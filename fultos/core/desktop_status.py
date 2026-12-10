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
        self.running: dict[str, tuple[str, str]] = {}
        for kind in ("task.created", "task.started", "task.progress", "task.finished",
                     "task.failed",
                     "channel.status", "voice.state", "voice.baseline", "voice.transcript",
                     "agent.paused", "agent.resumed", "approval.requested", "approval.resolved"):
            bus.subscribe(kind, self.handle)

    def handle(self, event: Event) -> None:
        if event.type == "approval.requested":
            self.overlay.set_status(approval=event.data)
        elif event.type == "approval.resolved":
            self.overlay.set_status(approval={})
        elif event.type == "channel.status" and event.data.get("channel") == "telegram":
            self.overlay.set_status(telegram=str(event.data.get("state", "offline")))
        elif event.type == "voice.baseline":
            self.mic_baseline = str(event.data.get("state", "off"))
        elif event.type == "voice.state":
            state = event.data.get("state", "idle")
            self.overlay.set_status(mic=self.mic_baseline if state == "idle" else str(state),
                                    level=event.data.get("level", 0))
        elif event.type == "voice.transcript":
            self.overlay.set_status(transcript=event.data["text"], transcript_seq=monotonic_ns())
        elif event.type == "task.created":
            title = _label(event.data.get("title", ""))
            state = {} if self.task_id else {
                "agent": "queued", "task": title, "step": "", "timing": "",
            }
            self.overlay.set_status(ack_seq=monotonic_ns(), **state)
        elif event.type == "task.started" and event.task_id:
            self.running[event.task_id] = _label(event.data.get("title", "")), ""
            self._show(event.task_id)
        elif event.type == "task.progress" and event.task_id in self.running:
            title, _ = self.running[event.task_id]
            items = event.data.get("items", [])
            step = next((_label(item["goal"]) for item in items if item["status"] == "doing"), "")
            if step.startswith(("windows.", "browser.", "system.", "screen.")):
                step = step.split(".", 1)[1].replace("_", " ").capitalize()
            position = str(event.data.get("position", ""))
            self.running[event.task_id] = (step or title, position)
            if event.task_id == self.task_id:
                self._show(event.task_id)
        elif event.type in ("agent.paused", "agent.resumed"):
            self.overlay.set_status(agent="paused" if event.type == "agent.paused" else "running")
        elif event.type in ("task.finished", "task.failed"):
            self.running.pop(event.task_id or "", None)
            if event.task_id == self.task_id or not self.running:
                if self.running:
                    self._show(next(reversed(self.running)))
                else:
                    self.task_id = None
                    status = event.data.get("status")
                    agent = {"cancelled": "stopped", "paused": "paused", "failed": "error"}
                    summary = event.data.get("summary") or (
                        "Task stopped" if status == "cancelled" else ""
                    )
                    self.overlay.set_status(
                        agent=agent.get(status, "ready"), step="", task=_label(summary),
                        timing=event.data.get("timing", ""),
                    )

    def _show(self, task_id: str) -> None:
        self.task_id = task_id
        title, position = self.running[task_id]
        self.overlay.set_status(agent="running", task=title, step=position)


def _label(raw: object) -> str:
    return " ".join(redact(str(raw)).split())[:180]
