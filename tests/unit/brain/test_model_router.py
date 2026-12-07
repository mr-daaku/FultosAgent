"""T1.1 — model_router: 06 §4 routing rules, fallback chains, models.json loading."""

from __future__ import annotations

from pathlib import Path

from fultos.brain.model_router import ModelRouter
from fultos.core.config import ModelEntry

ROOT = Path(__file__).resolve().parents[3]


def make(name: str, task: str, fallbacks: list[str] | None = None,
         model_id: str | None = None) -> ModelEntry:
    return ModelEntry.model_validate({
        "name": name, "model_id": model_id or f"provider/{name}", "task": task,
        "base_url": "https://example.invalid/v1", "api_key_env": "ANY_KEY",
        "fallbacks": fallbacks or [],
    })


def router() -> ModelRouter:
    return ModelRouter([
        make("fast-main", "fast"),
        make("reasoning-main", "reasoning", fallbacks=["fast-main"]),
        make("vision-main", "vision"),
        make("coding-main", "coding"),
    ])


def test_step0_complex_task_picks_reasoning_then_fast() -> None:
    r = router()
    complex_task = "Please plan and implement the whole workflow for me " + "x" * 180
    assert r.pick(complex_task, 0).name == "reasoning-main"
    assert r.pick(complex_task, 1).name == "fast-main"  # reasoning plans, fast executes


def test_short_routine_task_stays_on_fast() -> None:
    r = router()
    assert r.pick("open notepad", 0).name == "fast-main"
    assert r.is_complex("hi") is False and r.is_complex("x" * 201) is True


def test_image_step_routes_to_vision() -> None:
    r = router()
    assert r.pick("what is on screen", 3, needs_image=True).name == "vision-main"
    # no vision configured → falls back to the default role
    no_vision = ModelRouter([make("f", "fast")])
    assert no_vision.pick("look", 0, needs_image=True).name == "f"


def test_recovery_after_two_failures_uses_reasoning() -> None:
    r = router()
    assert r.pick("click the button", 5, failures=1).name == "fast-main"
    assert r.pick("click the button", 5, failures=2).name == "reasoning-main"


def test_coding_keywords_route_to_coding_role() -> None:
    r = router()
    assert r.pick("write a python script to zip files", 0).name == "coding-main"
    assert r.pick("write a python script", 0, failures=2).name == "reasoning-main"  # failures win


def test_fallback_chain_resolves_names_and_skips_unknown() -> None:
    r = router()
    primary = r.get("reasoning-main")
    assert primary is not None
    chain = [e.name for e in r.fallback_chain(primary)]
    assert chain == ["fast-main"]
    lonely = make("solo", "fast", fallbacks=["ghost", "solo"])
    assert r.fallback_chain(lonely) == []  # unknown name warned, self never repeated


def test_default_router_loads_shipped_models_json() -> None:
    r = ModelRouter()  # reads models.json from the repo root (owner-filled, 13 §1)
    assert r.models, "router must load at least one model"
    assert {"fast", "reasoning"} <= {m.task for m in r.models}
    assert not any(m.is_placeholder for m in r.models)


def test_router_logs_ready_line_to_brain_log() -> None:
    router()
    content = (ROOT / "logs" / "brain.log").read_text(encoding="utf-8")
    assert "router ready: " in content and "fast=1" in content


def test_pick_returns_none_when_no_models() -> None:
    assert ModelRouter([]).pick("anything", 0) is None
