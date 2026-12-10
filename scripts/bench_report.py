"""Gather independent desktop evidence and render aggregate benchmark timings."""

from __future__ import annotations

import argparse
import json
import math
import wave
from collections import defaultdict
from pathlib import Path
from statistics import median

from fultos.drivers.screen.capture import grab
from fultos.drivers.windows import start_menu, win_api
from scripts.bench_fixtures import COMMANDS

_EXPECT_TOOLS = {
    1: {"windows.open_app"}, 2: {"windows.notepad_write", "keyboard.type_text"},
    4: {"windows.open_app"}, 5: {"browser.play_youtube"}, 6: {"browser.youtube_control"},
    7: {"browser.youtube_control"}, 8: {"browser.scroll_page", "mouse.scroll"},
    9: {"browser.web_search"}, 10: {"windows.open_app"}, 11: {"system.volume"},
    12: {"screen.screenshot"}, 13: {"windows.minimize"}, 15: {"browser.open_url"},
    16: {"windows.open_app"}, 17: {"browser.play_youtube"}, 21: {"windows.close_window"},
    18: {"windows.press_control"}, 19: {"windows.press_control"},
    20: {"windows.press_control"}, 22: {"windows.press_control"},
    23: {"browser.scroll_page", "mouse.scroll"}, 24: {"windows.press_control"},
}
_STAGES = ("stt", "queue", "route", "compile", "plan_llm", "observe", "llm", "tool",
           "verify", "first_action", "first_verified", "app_load", "overhead", "total")


def wav_for(path: Path, text: str) -> Path:
    if path.is_file():
        return path
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        stream = Dispatch("SAPI.SpFileStream")
        stream.Format.Type = 18  # SAFT16kHz16BitMono
        stream.Open(str(path.resolve()), 3, False)
        speaker = Dispatch("SAPI.SpVoice")
        speaker.AudioOutputStream = stream
        speaker.Speak(text, 16)
        stream.Close()
        speaker, stream = None, None
    finally:
        pythoncom.CoUninitialize()
    with wave.open(str(path), "rb") as stream:
        layout = stream.getframerate(), stream.getsampwidth(), stream.getnchannels()
        if layout != (16000, 2, 1):
            raise ValueError(f"SAPI produced unexpected WAV layout {layout}")
    return path


def evidence(case: int, fixture_window: int, tools: list[str]) -> bool:
    if case == 3:
        from fultos.drivers.ui import index

        for hwnd, _ in start_menu.open_windows("Calculator"):
            if any(row.automation_id == "CalculatorResults" and row.name.rstrip().endswith("84")
                   for row in index.snapshot(hwnd, fresh=True).elements):
                return True
        return False
    if case in (13, 21) and not fixture_window:
        return False
    if case == 10 and tools.count("windows.open_app") < 3:
        return False
    if case == 19 and tools.count("windows.press_control") < 2:
        return False
    if case == 17 and "windows.open_app" not in tools:
        return False
    expected = _EXPECT_TOOLS.get(case)
    return bool(expected and set(tools).intersection(expected))


def screenshot(path: Path) -> None:
    hwnd = win_api.foreground_window()
    if not hwnd or not (bounds := win_api.rect(hwnd)):
        return
    left, top, right, bottom = bounds
    if right > left and bottom > top:
        try:
            grab((left, top, right - left, bottom - top)).save(path)
        except OSError:
            return


def _pair(samples: list[float]) -> str:
    if not samples:
        return "—"
    ordered = sorted(samples)
    return f"{median(samples):.0f}/{ordered[math.ceil(.95 * len(samples)) - 1]:.0f}"


def load_runs(runs: Path) -> list[dict]:
    return [json.loads(line) for line in runs.read_text(encoding="utf-8").splitlines()]


def assess(rows: list[dict]) -> str:
    def stage(key: str, items: list[dict]) -> str:
        return _pair([item["timing"][key] for item in items
                      if item.get("timing", {}).get(key) is not None])

    providers = [item for item in rows if item.get("timing", {}).get("llm_calls")]
    voice = [item for item in rows if item["channel"] == "link"]
    actions = [item for item in rows if item.get("timing", {}).get("first_action_ms") is not None]
    deadlines = sum(item["outcome"] == "deadline" for item in rows)
    verified = sum(bool(item["success"]) for item in rows)
    return "\n".join((
        f"- Completed attempts: {len(rows)}. Deadline failures: {deadlines}.",
        f"- Matching tool evidence: {verified}/{len(rows)} before visual review.",
        f"- Speech end to transcript: {stage('stt_ms', voice)} ms p50/p95.",
        f"- Input to action dispatch: {stage('action_after_input_ms', actions)} ms p50/p95 "
        f"among {len(actions)} attempts reaching an action.",
        f"- Whole-task time: {stage('total_ms', rows)} ms p50/p95.",
        f"- Overhead after measured load waits: {stage('overhead_ms', rows)} ms p50/p95.",
        f"- LLM call time on {len(providers)} model-dependent attempts: "
        f"{stage('llm_ms', providers)} ms p50/p95.",
    ))


def render(runs: Path) -> str:
    grouped = defaultdict(list)
    for row in load_runs(runs):
        grouped[row["case"]].append(row)
    headings = ["Case", "Command", "Tool evidence", "Deadline", "LLM calls", *_STAGES]
    lines = ["| " + " | ".join(headings) + " |", "|" + " --- |" * len(headings)]
    for case, text in enumerate(COMMANDS, 1):
        rows = grouped.get(case, [])
        metrics = [row.get("timing", {}) for row in rows]
        pairs = [_pair([sample[key] for sample in metrics if sample.get(key) is not None])
                 for key in ("llm_calls", *[stage + "_ms" for stage in _STAGES])]
        verified = sum(bool(row["success"]) for row in rows)
        deadlines = sum(row["outcome"] == "deadline" for row in rows)
        cells = [str(case), text, f"{verified}/{len(rows)}", str(deadlines), *pairs]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("--summary", action="store_true")
    options = parser.parse_args()
    print(assess(load_runs(options.runs)) if options.summary else render(options.runs))
