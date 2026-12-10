"""Callbacks that connect Telegram commands to the local app."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from fultos.channels.base import InboundMessage
from fultos.channels.telegram.handlers import Deps
from fultos.core.inbound import submit_inbound
from fultos.core.latency import Latency, current
from fultos.security import gate
from fultos.storage.repositories import perf_repo, settings_repo, tasks_repo
from fultos.tools.base import ToolContext

if TYPE_CHECKING:
    from fultos.core.app import FultosApp

CURSOR_SETTING = "cursor.visible"


class TelegramCommands:
    def __init__(self, app: FultosApp) -> None:
        self.app = app

    def deps(self) -> Deps:
        app = self.app
        assert app.manager is not None
        return Deps(
            db=app.db, on_inbound=self.submit, status=self.status, plan=self.plan, stop=self.stop,
            screenshot=self.screenshot, voice=app.speaker.command if app.speaker else None,
            cursor=self.cursor, link=self.link, mirror_link=self.mirror_link,
            deliver=app.manager.deliver_answer,
            is_busy=lambda: (app.manager is not None and not app.manager.parallel
                             and app.manager.active_task_id() is not None),
            approve=app.manager.approvals.resolve,
        )

    async def submit(self, message: InboundMessage) -> None:
        assert self.app.manager is not None
        await submit_inbound(self.app.manager, message)

    async def status(self) -> str:
        app = self.app
        assert app.manager is not None and app.registry is not None and app.settings is not None
        active = app.manager.active_task_id()
        state = f"running {active[:8]}" if active else "idle"
        voice = await app.speaker.status() if app.speaker else "unavailable"
        _, position = app.manager.plan_views()
        if position:
            state += f" | {position}"
        return (f"Fultos: {state} | tools: {len(app.registry)} | "
                f"mode: {app.settings.security.mode} | max_steps: {app.settings.agent.max_steps} | "
                f"PC voice: {voice} | "
                f"cursor: {self.cursor_status()}")

    async def plan(self) -> str:
        assert self.app.manager is not None
        plan, _ = self.app.manager.plan_views()
        return plan or "No active plan."

    async def stop(self) -> str:
        assert self.app.manager is not None
        count = await self.app.manager.cancel_all()
        return f"Stopping {count} task(s)." if count else "Nothing running."

    async def screenshot(self) -> str | None:
        app = self.app
        assert app.settings is not None and app.db is not None and app.registry is not None
        task_id = str(uuid4())
        trace = Latency()
        await tasks_repo.create(app.db, id=task_id, channel="telegram", input_text="/screenshot")
        trace.mark("start")
        marker = current.set(trace)
        try:
            path = await self._capture()
        finally:
            current.reset(marker)
        await tasks_repo.finish(app.db, task_id, status="done" if path else "failed")
        await perf_repo.record(app.db, task_id, "telegram", trace)
        return path

    async def _capture(self) -> str | None:
        app = self.app
        assert app.settings is not None and app.registry is not None
        name, args = "screen.screenshot", {"fmt": app.settings.screen.capture_format}
        decision = await gate.check(name, args, db=app.db, mode=app.settings.security.mode,
                                    registry=app.registry, actor="telegram")
        if not decision.allowed:
            return None
        ctx = ToolContext(settings=app.settings, db=app.db, bus=app.bus, actor="telegram")
        result = await app.registry.execute(name, args, ctx)
        if app.speaker:
            summary = "Screenshot saved on this PC." if result.ok else "Screenshot failed."
            await app.speaker.say(summary)
        return result.screenshot_path if result.ok else None

    def cursor_status(self) -> str:
        overlay = self.app.overlay
        if overlay is None or not overlay.ready:
            return "unavailable"
        return "on" if overlay.visible else "off"

    async def cursor(self, option: str) -> str:
        app = self.app
        if option not in ("", "on", "off"):
            return "Use /cursor on or /cursor off."
        if option and app.db is not None and app.overlay is not None:
            visible = option == "on"
            await settings_repo.set(app.db, CURSOR_SETTING, visible)
            app.overlay.set_visible(visible)
        return f"Virtual cursor is {self.cursor_status()}."

    def mirror_link(self) -> bool:
        return bool(self.app.link and self.app.link.config.mirror_to_telegram)

    async def link(self, option: str) -> str:
        runtime = self.app.link
        if runtime is None:
            return "Link unavailable."
        if option not in ("", "status", "regen", "regenerate", "off", "disable"):
            return "Use /link status, /link regen, or /link off."
        if option in ("regen", "regenerate"):
            if runtime.server.port is None:
                return "Link is off."
            await runtime.action("link.regen")
            return runtime._message or "Pairing key regenerated. Check the status pill."
        if option in ("off", "disable"):
            await runtime.action("link.disable")
        if runtime.server.port is None:
            return runtime._message or "Link is off."
        connected = "phone connected" if runtime.server.controller.active else "waiting for phone"
        return f"Link is on, port {runtime.server.port}, {connected}."
