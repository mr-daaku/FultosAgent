"""Replay the benchmark through the live FultosAgent worker on Windows."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
from argparse import Namespace
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from websockets.asyncio.client import connect  # noqa: E402
from websockets.exceptions import ConnectionClosed  # noqa: E402

from fultos.brain.loop_outcome import LoopOutcome  # noqa: E402
from fultos.core.lifecycle import set_dpi_awareness  # noqa: E402
from fultos.core.telegram_commands import TelegramCommands  # noqa: E402
from fultos.link import auth, netinfo, protocol  # noqa: E402
from fultos.storage.db import Database  # noqa: E402
from fultos.storage.repositories import settings_repo  # noqa: E402
from fultos.tools.system.volume import volume  # noqa: E402
from scripts.bench_fixtures import COMMANDS, Boundary, Fixture  # noqa: E402
from scripts.bench_report import evidence, screenshot, wav_for  # noqa: E402
from scripts.mock_phone import keepalive, pair, send_wav  # noqa: E402
from tests.integration.test_telegram_flow import OWNER_ID, FakeChannel, make_update  # noqa: E402

TRANSPORTS = ("telegram", "dev", "link", "telegram", "dev")


async def _latest(db: Database, after: int) -> dict:
    while True:
        row = await db.fetchone(
            "SELECT rowid AS seq, * FROM tasks WHERE rowid > ? AND perf_json IS NOT NULL"
            " ORDER BY rowid DESC LIMIT 1", (after,),
        )
        if row:
            return row
        await asyncio.sleep(.035)


async def _phone(address: str, key: str, sample: Path) -> str:
    async with connect(address, proxy=None, ping_interval=None) as socket:
        ready = await pair(socket, key, str(uuid4()))
        if ready["t"] != "ready":
            return str(ready.get("code", "PAIR_FAILED"))
        ping = asyncio.create_task(keepalive(socket))
        try:
            await send_wav(socket, sample, "auto")
            while True:
                item = protocol.read_json(await socket.recv())
                if item["t"] == "reply" and item.get("kind") in {"done", "error", "question"}:
                    return "transcribed"
                if item["t"] == "error":
                    return str(item["code"])
        finally:
            ping.cancel()
            await asyncio.gather(ping, return_exceptions=True)


async def _attempt(app, bot: FakeChannel, fixture: Fixture, args, number: int, trial: int,
                   address: str, key: str) -> dict:
    text = COMMANDS[number - 1]
    await fixture.prepare(number, args.output)
    channel = args.channel or TRANSPORTS[trial % len(TRANSPORTS)]
    prior = await app.db.fetchone("SELECT COALESCE(MAX(rowid), 0) AS seq FROM tasks")
    outcome = "no-task"
    data = {}
    try:
        async with asyncio.timeout(args.timeout + 31 if channel == "link" else args.timeout + 5):
            if channel == "telegram":
                bot.sent.clear()
                bot.edits.clear()
                await bot._dispatch(make_update(text), None)
            elif channel == "dev":
                await app.manager.submit(text, channel=channel)
            else:
                wav_path = (args.wav_dir or args.output) / f"case-{number}.wav"
                sample = await asyncio.to_thread(wav_for, wav_path, text)
                outcome = await _phone(address, key, sample)
                if outcome != "transcribed":
                    return {"case": number, "trial": trial + 1, "channel": channel,
                            "outcome": outcome, "success": False}
            data = await _latest(app.db, prior["seq"])
            outcome = "deadline" if data["summary"] == "Benchmark deadline." else data["status"]
    except (TimeoutError, ConnectionClosed):
        outcome = "no-result"
    tools = list(fixture.tools or [])
    matches = await asyncio.to_thread(evidence, number, fixture.hwnd, tools)
    verified = not fixture.denied and outcome == "done" and matches
    if args.images and verified and trial == 0:
        await asyncio.to_thread(screenshot, args.output / f"case-{number:02}.png")
    return {"case": number, "trial": trial + 1, "channel": channel, "outcome": outcome,
            "success": verified, "denied": fixture.denied, "tools": tools,
            "timing": json.loads(data["perf_json"]) if data else {}}


async def run(args: Namespace) -> int:
    set_dpi_awareness()
    from fultos.core.app import FultosApp

    # The real Telegram handler runs against a local test update and an in-memory transport.
    os.environ["OWNER_TELEGRAM_ID"] = str(OWNER_ID)
    args.output.mkdir(parents=True, exist_ok=True)
    app = FultosApp(db_path=args.output / "tasks.db")
    if not await app.start():
        return 1
    assert app.voice and app.speaker and app.manager and app.link and app.bus and app.db
    assert app.registry is not None
    fixture = Fixture()
    boundary = Boundary(app.registry, fixture)
    app.registry = app.manager._registry = boundary
    original = app.manager._runner_for()

    async def bounded(*inputs):
        try:
            async with asyncio.timeout(args.timeout):
                return await original(*inputs)
        except TimeoutError:
            return LoopOutcome("failed", "Benchmark deadline.")

    app.manager._runner = bounded
    bot = FakeChannel(bus=app.bus, deps=TelegramCommands(app).deps())
    initial_volume = None
    try:
        with contextlib.suppress(Exception):
            initial_volume = await asyncio.to_thread(volume)
        app.bus.subscribe("approval.requested", lambda e: app.manager.approvals.resolve(
            e.data["id"], False,
        ))
        await app.speaker.command("off")
        await settings_repo.set(app.db, "link.preferences", {"enabled": False})
        if args.voice_provider:
            app.link.bridge.stt.config.provider = args.voice_provider
            await app.link.bridge.stt.probe()
        if app.voice._warmup is not None:
            await app.voice._warmup
        await bot.start(polling=False)
        key = auth.new_key()
        await app.link.server.start(netinfo.LOOPBACK, 0, key)
        address = f"ws://127.0.0.1:{app.link.server.port}/link"
        results_path = args.output / "runs.jsonl"
        completed: set[tuple[int, int]] = set()
        if args.resume and results_path.exists():
            for line in results_path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                completed.add((row["trial"], row["case"]))
        with results_path.open("a" if args.resume else "w", encoding="utf-8") as stream:
            for trial in range(args.repeats):
                for number in args.cases:
                    if (trial + 1, number) in completed:
                        continue
                    result = await _attempt(app, bot, fixture, args, number, trial, address, key)
                    print(json.dumps(result), file=stream, flush=True)
                    marks = result.get("timing", {})
                    print(f"trial={trial+1} case={number:02} {result['channel']} "
                          f"{result['outcome']} ok={result['success']} "
                          f"ms={marks.get('total_ms')} llm={marks.get('llm_calls')}", flush=True)
    finally:
        if initial_volume is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(volume, initial_volume)
        with contextlib.suppress(Exception):
            await bot.stop()
        await app.stop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/perf/baseline"))
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=5)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--cases", type=int, nargs="+", choices=range(1, 26),
                        default=list(range(1, 26)))
    parser.add_argument("--images", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--channel", choices=("telegram", "dev", "link"))
    parser.add_argument("--wav-dir", type=Path)
    parser.add_argument("--voice-provider", choices=("auto", "local", "cloud"))
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
