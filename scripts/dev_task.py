"""Run a local task through the app's real worker without polling Telegram."""

from __future__ import annotations

import asyncio

from fultos.core import lifecycle
from fultos.core.event_bus import Event
from fultos.security.secrets import redact
from fultos.storage.repositories import task_plans_repo, tasks_repo


async def run(text: str) -> int:
    lifecycle.set_dpi_awareness()
    from fultos.core.app import FultosApp

    app = FultosApp()
    if not await app.start():
        print("Could not start the local task worker. See logs/core.log.")
        return 1
    assert app.bus is not None and app.manager is not None
    assert app.db is not None and app.settings is not None
    completed: asyncio.Future[Event] = asyncio.get_running_loop().create_future()
    task_id: str | None = None

    def finished(event: Event) -> None:
        if event.task_id == task_id and not completed.done():
            completed.set_result(event)

    def progress(event: Event) -> None:
        if event.task_id != task_id:
            return
        if name := event.data.get("tool"):
            print(f"step={event.data.get('step')} tool={name}", flush=True)
        elif checklist := event.data.get("plan"):
            print(redact(checklist), flush=True)

    for kind in ("task.finished", "task.failed"):
        app.bus.subscribe(kind, finished)
    app.bus.subscribe("task.progress", progress)
    stopping = asyncio.create_task(app.wait_for_stop())
    try:
        task_id = await app.manager.submit(text, channel="dev")
        print(f"task={task_id}", flush=True)
        done, _ = await asyncio.wait(
            (completed, stopping), timeout=app.settings.agent.max_task_seconds + 30,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if stopping in done:
            print("Local agent stopped.")
            return 1
        if completed not in done:
            await app.manager.cancel(task_id)
            print("Local task timed out.")
            return 1
        row = await tasks_repo.get(app.db, task_id)
        if row is None:
            print("Task result missing.")
            return 1
        saved = await task_plans_repo.get(app.db, task_id)
        if saved and saved["state"]["steps"]:
            steps = saved["state"]["steps"]
            done = sum(step["status"] == "done" for step in steps)
            print(f"plan_done={done}/{len(steps)}")
        print(f"{row['status']} steps={row['steps_count']} replans={row['replans']} "
              f"verify_failures={row['verify_failures']}")
        print(redact(row["summary"] or ""))
        return 0 if row["status"] == "done" else 1
    finally:
        stopping.cancel()
        await asyncio.gather(stopping, return_exceptions=True)
        await app.stop()
