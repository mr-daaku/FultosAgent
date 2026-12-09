from unittest.mock import Mock

from fultos.core.link_runtime import LinkRuntime
from fultos.core.link_settings import LinkCfg
from fultos.link.netinfo import LOOPBACK
from fultos.link.protocol import Json
from fultos.storage.db import Database


async def test_address_apply_publishes_only_stable_listener_state(monkeypatch) -> None:
    states: list[Json] = []
    runtime = LinkRuntime(LinkCfg(), Mock(spec=Database), states.append)

    async def apply(action: str, values: Json) -> str:
        assert action == "link.apply"
        runtime.refresh()  # During the restart the listener is stopped.
        socket = Mock()
        socket.getsockname.return_value = (LOOPBACK.address, 8770)
        runtime.server.listener = Mock(sockets=[socket])
        runtime.server.adapter = LOOPBACK
        return "Saved."

    monkeypatch.setattr(runtime.controls, "run", apply)
    await runtime.action("link.apply")
    assert len(states) == 1
    assert states[0]["address"] == "127.0.0.1:8770"
    assert states[0]["enabled"]
