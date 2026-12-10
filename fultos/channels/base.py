"""channels/base.py — channel contract + core⇄channel message models (05 §4).

Channels are the top layer (03 §3): they never import `tools` — they emit
`InboundMessage` into core and render `OutboundEvent`s that core sends back
(here via the event bus, 03 §9). One subclass per channel, see 10 §4.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field

from fultos.core.event_bus import EventBus


class Attachment(BaseModel):
    """Inbound file/photo reference (05 §4)."""

    kind: Literal["image", "file"]
    path: str | None = None
    b64: str | None = None


class InboundMessage(BaseModel):
    """Owner → core (05 §4). Channels only ever emit this into core."""

    channel: str
    user_ref: str
    text: str = ""
    attachments: list[Attachment] = Field(default_factory=list)
    message_ref: str | None = None
    is_voice: bool = False
    received_ns: int | None = None
    stt_end_ns: int | None = None
    stt_backend: str = ""


class ConfirmRequest(BaseModel):
    """Pending confirmation payload for OutboundEvent.kind == "confirm" (T1.10)."""

    id: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    risk: int
    reason: str
    expires_s: int


class OutboundEvent(BaseModel):
    """core → channel (05 §4)."""

    kind: Literal["text", "progress", "image", "confirm", "done", "error", "typing"]
    task_id: str | None = None
    text: str | None = None
    image_path: str | None = None
    confirm: ConfirmRequest | None = None


class Channel(ABC):
    """One transport. Registered in core/app.py (10 §4)."""

    name: ClassVar[str]

    def __init__(self, *, bus: EventBus | None = None) -> None:
        self.bus = bus

    @abstractmethod
    async def start(self) -> None:
        """Connect (polling/websocket). Must degrade, not crash, when unavailable."""

    @abstractmethod
    async def stop(self) -> None:
        """Disconnect cleanly (idempotent)."""

    @abstractmethod
    async def send(self, event: OutboundEvent) -> None:
        """Render one OutboundEvent to the owner."""
