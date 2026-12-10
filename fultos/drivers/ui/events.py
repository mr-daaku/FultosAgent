"""Wake desktop probes with Windows accessibility events."""

from __future__ import annotations

import asyncio
import ctypes
import threading
from collections.abc import Callable
from contextvars import ContextVar
from ctypes import wintypes
from typing import TypeVar

T = TypeVar("T")
enabled: ContextVar[bool] = ContextVar("desktop_event_wait", default=False)
_FOREGROUND = 3
_OBJECTS = (0x8002, 0x8003, 0x800C)


class WinEvents:
    def __init__(self) -> None:
        self._ready = threading.Event()
        self._guard = threading.Lock()
        self._listeners: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
        self._thread: threading.Thread | None = None
        self.available = False
        self.generation = 0

    def start(self) -> bool:
        with self._guard:
            if self._thread is None:
                self._thread = threading.Thread(target=self._listen, daemon=True, name="Fultos UI")
                self._thread.start()
        self._ready.wait(.3)
        return self.available

    def watch(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Event]:
        listener = asyncio.get_running_loop(), asyncio.Event()
        with self._guard:
            self._listeners.append(listener)
        return listener

    def unwatch(self, listener: tuple[asyncio.AbstractEventLoop, asyncio.Event]) -> None:
        with self._guard:
            self._listeners.remove(listener)

    def _notify(self) -> None:
        with self._guard:
            self.generation += 1
            for loop, event in self._listeners:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(event.set)

    def _listen(self) -> None:
        try:
            self._pump()
        except (AttributeError, OSError):
            self.available = False
        finally:
            self._ready.set()

    def _pump(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback = ctypes.WINFUNCTYPE(
            None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
            wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
        )

        @callback
        def on_event(_hook, _event, hwnd, object_id, _child, _thread, _time):
            if hwnd and object_id in (0, -4):
                self._notify()

        install = user32.SetWinEventHook
        install.restype = wintypes.HANDLE
        install.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, callback,
                            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
        user32.UnhookWinEvent.argtypes = (wintypes.HANDLE,)
        hooks = [install(kind, kind, None, on_event, 0, 0, 2)
                 for kind in (_FOREGROUND, *_OBJECTS)]
        self.available = any(hooks)
        self._ready.set()
        try:
            if self.available:
                message = wintypes.MSG()
                while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
        finally:
            for hook in filter(None, hooks):
                user32.UnhookWinEvent(hook)
            self.available = False


source = WinEvents()


async def changed(seconds: float) -> None:
    if not enabled.get() or not await asyncio.to_thread(source.start):
        await asyncio.sleep(seconds)
        return
    listener = source.watch()
    try:
        try:
            await asyncio.wait_for(listener[1].wait(), seconds)
        except TimeoutError:
            pass
    finally:
        source.unwatch(listener)


async def appeared(probe: Callable[[], T | None], seconds: float) -> T | None:
    if enabled.get() and await asyncio.to_thread(source.start):
        return await until(probe, seconds)
    clock = asyncio.get_running_loop().time
    deadline = clock() + seconds
    while True:
        result = await asyncio.to_thread(probe)
        if result is not None or clock() >= deadline:
            return result
        await asyncio.sleep(min(.15, max(0, deadline - clock())))


async def until(probe: Callable[[], T | None], seconds: float) -> T | None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    listener = source.watch()
    try:
        while True:
            listener[1].clear()
            result = await asyncio.to_thread(probe)
            remaining = deadline - loop.time()
            if result is not None or remaining <= 0:
                return result
            try:
                await asyncio.wait_for(listener[1].wait(), remaining)
            except TimeoutError:
                return await asyncio.to_thread(probe)
    finally:
        source.unwatch(listener)
