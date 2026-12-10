import asyncio
import json
from pathlib import Path

from fultos.core import latency
from fultos.storage.db import Database
from fultos.storage.repositories import perf_repo, steps_repo, tasks_repo


def test_overlapping_waits_are_subtracted_once() -> None:
    unit = latency.NS_PER_MS
    trace = latency.Latency(0, 10 * unit, "local")
    trace.mark("first_action", 18 * unit)
    trace.mark("done", 40 * unit)
    trace.add("app_load", 20 * unit, 30 * unit)
    trace.add("app_load", 25 * unit, 35 * unit)
    assert trace.summary()["app_load_ms"] == 15
    assert trace.summary()["overhead_ms"] == 25
    assert trace.summary()["action_after_input_ms"] == 8


async def test_trace_stays_in_its_task_and_thread() -> None:
    async def work() -> latency.Latency:
        trace = latency.Latency()
        token = latency.current.set(trace)
        try:
            await asyncio.to_thread(latency.mark, "first_action")
            with latency.measure("llm", "fast"):
                await asyncio.sleep(0)
            return trace
        finally:
            latency.current.reset(token)

    traces = await asyncio.gather(work(), work())
    for trace in traces:
        assert "first_action" in trace.marks
        assert [span.stage for span in trace.spans] == ["llm"]
    assert latency.current.get() is None


async def test_persists_summary_and_per_step_spans(tmp_path: Path) -> None:
    db = Database(tmp_path / "perf.db")
    await db.connect()
    try:
        await tasks_repo.create(db, id="timing", channel="dev", input_text="private")
        trace = latency.Latency()
        trace.add("tool", trace.origin, trace.origin + latency.NS_PER_MS, "windows.open_app")
        await perf_repo.record(db, "timing", "dev", trace)
        task = await tasks_repo.get(db, "timing")
        assert json.loads(task["perf_json"])["tool_ms"] == 1
        steps = await steps_repo.list_for_task(db, "timing")
        assert steps[0]["stage"] == "tool" and steps[0]["started_offset_ms"] == 0
        report = await perf_repo.recent(db)
        assert "tool 1ms" in report and "private" not in report
    finally:
        await db.close()
