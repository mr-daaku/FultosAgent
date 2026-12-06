"""T0.5 — event bus: routing, wildcard, isolation, unsubscribe (03 §9)."""

from __future__ import annotations

from fultos.core.event_bus import WILDCARD, Event, EventBus


async def test_publish_routes_exact_and_wildcard_subscribers() -> None:
    bus = EventBus()
    seen: list[tuple[str, str]] = []
    bus.subscribe("task.created", lambda e: seen.append(("exact", e.type)))

    async def wildcard_handler(e: Event) -> None:
        seen.append(("wild", e.type))

    bus.subscribe(WILDCARD, wildcard_handler)
    event = await bus.emit("task.created", task_id="t1", step=3)
    assert seen == [("exact", "task.created"), ("wild", "task.created")]
    assert event.task_id == "t1" and event.data == {"step": 3}
    assert event.ts  # ISO timestamp auto-filled


async def test_failing_handler_is_isolated() -> None:
    bus = EventBus()
    seen: list[str] = []

    def broken(_e: Event) -> None:
        raise RuntimeError("boom")

    bus.subscribe("tool.started", broken)
    bus.subscribe("tool.started", lambda e: seen.append("second-still-runs"))
    await bus.emit("tool.started")  # must not raise
    assert seen == ["second-still-runs"]


async def test_unsubscribe_and_counts() -> None:
    bus = EventBus()
    handler = lambda e: None  # noqa: E731
    bus.subscribe("log", handler)
    bus.subscribe("log", handler)  # idempotent
    assert bus.subscriber_count("log") == 1
    assert bus.subscriber_count() == 1
    bus.unsubscribe("log", handler)
    assert bus.subscriber_count("log") == 0
    await bus.emit("log")  # no handlers left — no error


async def test_no_subscribers_is_noop() -> None:
    bus = EventBus()
    event = await bus.emit("screen.changed", hash="abc")
    assert event.type == "screen.changed" and event.data == {"hash": "abc"}


def test_event_model() -> None:
    e = Event(type="agent.paused")
    assert e.task_id is None and e.data == {} and e.ts
