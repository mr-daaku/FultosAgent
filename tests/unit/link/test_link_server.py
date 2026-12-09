from collections.abc import AsyncIterator

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from fultos.link import auth, protocol
from fultos.link.netinfo import LOOPBACK
from fultos.link.server import LinkServer
from scripts.mock_phone import pair


@pytest.fixture
async def server() -> AsyncIterator[tuple[LinkServer, str, str]]:
    link, key = LinkServer(), auth.new_key()
    await link.start(LOOPBACK, 0, key)
    try:
        yield link, key, f"ws://127.0.0.1:{link.port}/link"
    finally:
        await link.stop()


async def test_bad_key_five_times_then_rate_limited(server) -> None:
    _, _, url = server
    bad = auth.new_key()
    for code in ["BAD_KEY"] * 5 + ["RATE_LIMITED"]:
        async with connect(url) as client:
            assert (await pair(client, bad, "wrong"))["code"] == code
            with pytest.raises(ConnectionClosed):
                await client.recv()


async def test_no_action_before_auth(server) -> None:
    link, _, url = server
    async with connect(url) as client:
        await client.send('{"t":"text","text":"hello"}')
        assert protocol.read_json(await client.recv())["code"] == "BAD_MESSAGE"
        await client.wait_closed()
        assert client.close_code == 1008
    assert link.controller.active is None


async def test_oversize_audio_still_closes_session(server) -> None:
    _, key, url = server
    async with connect(url) as client:
        assert (await pair(client, key, "phone"))["t"] == "ready"
        await client.send(protocol.HEADER.pack(2, 0, 0) + bytes(protocol.MAX_AUDIO + 1))
        assert protocol.read_json(await client.recv())["code"] == "TOO_LARGE"
        await client.wait_closed()
        assert client.close_code == 1009


async def test_controller_busy_and_same_device_replaces(server) -> None:
    link, key, url = server
    async with connect(url) as first, connect(url) as second, connect(url) as replacement:
        assert (await pair(first, key, "same"))["t"] == "ready"
        assert (await pair(second, key, "other"))["code"] == "BUSY"
        assert (await pair(replacement, key, "same"))["t"] == "ready"
        await first.wait_closed()
        assert link.controller.active.device_id == "same"
        await replacement.send('{"t":"ping","ts":73}')
        assert protocol.read_json(await replacement.recv()) == {"t": "pong", "ts": 73}
        await link.regenerate(auth.new_key())
        await replacement.wait_closed()
