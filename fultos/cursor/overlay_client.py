"""Drive and restart the cursor and status pill subprocess over JSON lines (05 §4)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fultos.core.config import CursorCfg
from fultos.core.logger import get_logger
from fultos.cursor import animator
from fultos.cursor.cursor_state import decode, encode

log = get_logger("cursor")

ROOT = Path(__file__).resolve().parents[2]
READY_TIMEOUT_S = 8.0
RESTART_DELAY_S = 1.0


class OverlayClient:
    """Handle to the overlay process. All sends are non-blocking and safe."""

    def __init__(self, cfg: CursorCfg | None = None, *,
                 argv: list[str] | None = None, max_restarts: int = 3,
                 ready_timeout: float = READY_TIMEOUT_S,
                 restart_delay: float = RESTART_DELAY_S,
                 visible: bool | None = None, status_bar: bool = False,
                 on_stop_requested: Callable[[], None] | None = None) -> None:
        self.cfg = cfg or CursorCfg()
        self.visible = self.cfg.enabled if visible is None else visible
        self.status_bar = status_bar
        self._on_stop_requested = on_stop_requested
        self._status: dict[str, Any] = {}
        self.on_ui: Callable[[dict[str, Any]], None] | None = None
        self._argv = argv or [sys.executable, "-m", "fultos.cursor.overlay_process"]
        self.max_restarts = max_restarts
        self.ready_timeout = ready_timeout
        self.restart_delay = restart_delay
        self.enabled = True
        self.events: list[dict[str, Any]] = []
        self._proc: asyncio.subprocess.Process | None = None
        self._ready = asyncio.Event()
        self._stopping = False
        self._restarts = 0
        self._last: tuple[float, float] = (0.0, 0.0)

    async def start(self) -> bool:
        """Spawn the overlay and wait for `{"evt":"ready"}`. False = degraded."""
        return await self._spawn()

    @property
    def ready(self) -> bool:
        proc = self._proc
        return (
            self.enabled and self._ready.is_set() and proc is not None and proc.returncode is None
        )

    async def _spawn(self) -> bool:
        svg = Path(self.cfg.svg_path)
        if not svg.is_absolute():
            svg = ROOT / svg
        config = json.dumps({"svg_path": str(svg), "size_px": self.cfg.size_px,
                             "hotspot": list(self.cfg.hotspot),
                             "speed": self.cfg.speed,
                             "show_label": self.cfg.show_label,
                             "keep_visible": self.cfg.keep_visible,
                             "status_bar": self.status_bar,
                             "visible": self.visible})
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self._argv, "--config", config,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, cwd=str(ROOT),
                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except Exception as exc:  # noqa: BLE001 — degrade, never crash the app
            log.warning(f"overlay spawn failed: {type(exc).__name__}: {exc}")
            self.enabled = False
            return False
        self._ready = asyncio.Event()
        asyncio.create_task(self._read(self._proc))
        try:
            await asyncio.wait_for(self._ready.wait(), self.ready_timeout)
        except TimeoutError:
            log.warning("overlay did not report ready — running without it")
            await self._kill()
            return False
        log.info(f"overlay ready (pid {self._proc.pid})")
        if self._status:
            self.send("status", **self._status)
        return True

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        """Consume overlay stdout until EOF, then restart-or-disable (03 §4)."""
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            obj = decode(line.decode("utf-8", "replace"))
            if obj is None:
                continue
            self.events.append(obj)
            if obj.get("evt") == "ready":
                self._ready.set()
            elif obj.get("evt") == "error":
                log.warning(f"overlay error: {obj.get('msg')}")
            elif obj.get("evt") == "stop_requested" and self.status_bar and not self._stopping:
                if self._on_stop_requested is not None:
                    self._on_stop_requested()
            elif obj.get("evt") == "ui" and self.status_bar and self.on_ui and not self._stopping:
                self.on_ui(obj)
        if self._stopping or not self.enabled or not self._ready.is_set():
            return  # never came up: start() owns the failure; no restart loop
        if self._restarts < self.max_restarts:
            self._restarts += 1
            log.warning(f"overlay died — restarting ({self._restarts}/{self.max_restarts})")
            await asyncio.sleep(self.restart_delay)
            if not self._stopping:
                await self._spawn()
        else:
            self.enabled = False
            log.error("overlay died repeatedly — cursor overlay disabled, agent continues")

    async def stop(self) -> None:
        """Ask the overlay to quit; kill it if it lingers. Idempotent."""
        self.send("quit")
        self._stopping = True
        proc = self._proc
        if proc is None:
            return
        try:
            await asyncio.wait_for(proc.wait(), 2.0)
        except TimeoutError:
            await self._kill()
        log.info("overlay stopped")

    async def _kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
                await proc.wait()
            except Exception:  # noqa: BLE001 — already gone
                pass

    def send(self, cmd: str, **fields: Any) -> bool:
        """Queue one protocol command. Never raises; False when no overlay."""
        if not self.visible and cmd not in ("hide", "quit", "status"):
            return False
        proc = self._proc
        if not self.enabled or self._stopping or proc is None or proc.stdin is None:
            log.debug(f"overlay send skipped ({cmd}) — no live overlay")
            return False
        try:
            proc.stdin.write(encode(cmd, **fields).encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 — a dead pipe must not kill a task
            log.warning(f"overlay send failed ({cmd}): {type(exc).__name__}: {exc}")
            return False
        return True

    def show(self) -> bool:
        return self.send("show")

    def hide(self) -> bool:
        return self.send("hide")

    def set_visible(self, visible: bool) -> bool:
        self.visible = visible
        return self.show() if visible else self.hide()

    def move(self, x: int, y: int, *, ms: int | None = None) -> bool:
        """Glide to (x, y); duration from cursor.speed unless `ms` given."""
        if ms is None:
            ms = self.travel_ms(x, y)
        ok = self.send("move", x=int(x), y=int(y), ms=int(ms), curve="ease")
        if ok:
            self._last = (float(x), float(y))
        return ok

    def travel_ms(self, x: int, y: int) -> int:
        distance = ((x - self._last[0]) ** 2 + (y - self._last[1]) ** 2) ** 0.5
        return animator.move_duration_ms(distance, self.cfg.speed)

    def click(self, x: int, y: int, button: str = "left") -> bool:
        return self.send("click", x=int(x), y=int(y), button=button)

    def state(self, value: str) -> bool:
        return self.send("state", value=value)

    def label(self, text: str) -> bool:
        return self.send("label", text=str(text))

    def set_status(self, **values: Any) -> None:
        self._status.update(values)
        self.send("status", **self._status)
