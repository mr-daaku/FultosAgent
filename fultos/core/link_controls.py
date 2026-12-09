"""Settings and network actions invoked from the local desktop."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fultos.core.link_settings import LinkCfg
from fultos.link import firewall, netinfo
from fultos.link.protocol import Json
from fultos.link.screen_stream import monitor_info

if TYPE_CHECKING:
    from fultos.core.link_runtime import LinkRuntime

NETWORK_ACTIONS = frozenset({"link.apply", "link.test", "link.firewall", "link.screen"})


class LinkControls:
    def __init__(self, owner: LinkRuntime) -> None:
        self.owner = owner
        self.adapters: list[netinfo.Adapter] = []
        self.monitors: list[Json] = []

    async def scan(self) -> None:
        self.adapters, self.monitors = await asyncio.gather(
            asyncio.to_thread(netinfo.adapters), asyncio.to_thread(monitor_info),
        )

    def panel(self) -> Json:
        cfg = self.owner.config
        return {"adapters": [{"name": a.name, "ip": a.address} for a in self.adapters],
                "monitors": self.monitors,
                "bind": cfg.bind, "port": cfg.port, "key_mode": cfg.key_mode,
                "screen": cfg.screen.model_dump(), "mirror_to_telegram": cfg.mirror_to_telegram}

    async def run(self, action: str, event: Json) -> str:
        owner = self.owner
        if action == "link.apply":
            return await self._apply(event)
        if action == "link.screen":
            config = LinkCfg.model_validate({**owner.config.model_dump(),
                                             "screen": event.get("values")})
            owner.config = config
            await owner.save()
            return "Saved."
        if action == "link.firewall":
            accepted = await asyncio.to_thread(firewall.request_allow, owner.config.port)
            return "Windows firewall rule requested." if accepted else "Firewall request cancelled."
        await self.scan()
        host = owner.server.adapter
        port = owner.server.port
        if host and port and await netinfo.check_listener(host.address, port):
            return "Listener reachable from this PC."
        return "Enable Link or check the adapter and port."

    async def _apply(self, event: Json) -> str:
        owner = self.owner
        old = owner.config
        values = event.get("values", {})
        if not isinstance(values, dict):
            raise ValueError("Invalid Link settings.")
        candidate = LinkCfg.model_validate({**old.model_dump(), **{
            key: values[key] for key in ("bind", "port", "key_mode", "mirror_to_telegram")
            if key in values
        }})
        await self.scan()
        await asyncio.to_thread(netinfo.select, candidate.bind)
        running = owner.server.port is not None
        changed = (old.bind, old.port, old.key_mode) != (
            candidate.bind, candidate.port, candidate.key_mode,
        )
        if running and changed:
            await owner.server.stop()
        owner.config = candidate
        if running and changed and not await owner.enable():
            owner.config = old
            await owner.enable()
            return "Could not apply the new listener address or port."
        await owner.save()
        return "Saved."
