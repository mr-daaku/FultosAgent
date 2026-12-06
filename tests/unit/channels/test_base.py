"""T1.6 — channels/base.py: the 05 §4 internal contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fultos.channels.base import (
    Attachment,
    Channel,
    ConfirmRequest,
    InboundMessage,
    OutboundEvent,
)


def test_inbound_message_defaults() -> None:
    message = InboundMessage(channel="telegram", user_ref="42")
    assert message.text == ""
    assert message.attachments == [] and message.is_voice is False
    assert message.message_ref is None


def test_attachment_kinds() -> None:
    image = Attachment(kind="image", path="data/screenshots/x.png")
    assert image.kind == "image" and image.b64 is None
    with pytest.raises(ValidationError):
        Attachment(kind="video")  # type: ignore[arg-type]


def test_outbound_event_shape() -> None:
    event = OutboundEvent(kind="text", text="hi", task_id="t1")
    assert event.image_path is None and event.confirm is None
    with pytest.raises(ValidationError):
        OutboundEvent(kind="nope")  # type: ignore[arg-type]


def test_confirm_request_fields() -> None:
    request = ConfirmRequest(
        id="c1", tool="shell.run_command", risk=3, reason="HIGH", expires_s=120
    )
    assert request.args == {} and request.risk == 3


def test_channel_is_abstract() -> None:
    with pytest.raises(TypeError):
        Channel()  # type: ignore[abstract]
