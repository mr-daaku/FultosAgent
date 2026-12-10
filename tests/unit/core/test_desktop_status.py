import asyncio
from unittest.mock import Mock

from fultos.channels.telegram.notifier import Notifier
from fultos.core.desktop_status import DesktopStatus
from fultos.core.event_bus import Event, EventBus


async def test_desktop_ack_and_parallel_task_progress() -> None:
    bus = EventBus()
    overlay = Mock()
    desktop = DesktopStatus(overlay, bus)
    await bus.emit("task.created", task_id="a", title="open Calculator")
    assert overlay.set_status.call_args.kwargs["agent"] == "queued"
    assert overlay.set_status.call_args.kwargs["ack_seq"] > 0
    await bus.emit("task.started", task_id="a", title="open Calculator")
    await bus.emit("task.started", task_id="b", title="open Notepad")
    await bus.emit("task.finished", task_id="b", summary="Notepad verified", status="done")
    assert desktop.task_id == "a"
    await bus.emit("task.finished", task_id="a", summary="Displays 84.", status="done",
                   timing="total 120ms")
    assert overlay.set_status.call_args.kwargs["task"] == "Displays 84."
    assert overlay.set_status.call_args.kwargs["timing"] == "total 120ms"


async def test_telegram_ack_does_not_block_task_dispatch() -> None:
    sending, after = asyncio.Event(), asyncio.Event()

    async def slow_send(chat: int, message: str) -> int:
        sending.set()
        await after.wait()
        return 1

    async def edit(chat: int, msg: int, text: str) -> bool:
        return True

    notifier = Notifier(send_text=slow_send, edit_text=edit)
    notifier.chat_id = 1
    bus = EventBus()
    bus.subscribe("task.created", notifier.enqueue)
    async with asyncio.timeout(.2):
        await bus.publish(Event(type="task.created", task_id="a"))
        await sending.wait()
    assert not after.is_set()
    after.set()
    await notifier.close()
