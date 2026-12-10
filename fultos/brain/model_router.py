"""brain/model_router.py — picks the model role per step (06 §4).

Roles come from models.json `task` fields. Rules (06 §4): step 0 of a complex task
(text > 200 chars or plan/build/debug keywords) → `reasoning` plans first; any step
needing an image → `vision`; recovery after 2 failures → `reasoning`; otherwise
`fast`. `fallback_chain()` resolves models.json `fallbacks` for fail-over (13 §1).
"""

from __future__ import annotations

from fultos.core.config import ModelEntry, load_models, models_by_role
from fultos.core.logger import get_logger

log = get_logger("brain")

COMPLEX_KEYWORDS = ("plan", "build", "debug", "design", "implement", "refactor", "automate")
CODING_KEYWORDS = ("script", "code", "python", "powershell", "function", "bug")
COMPLEX_MIN_CHARS = 200  # 06 §4


class ModelRouter:
    """Resolves (task, step, state) → concrete ModelEntry using models.json."""

    def __init__(self, models: list[ModelEntry] | None = None) -> None:
        self.models = models if models is not None else load_models()
        self._by_role = models_by_role(self.models)
        self._by_name = {m.name: m for m in self.models}
        log.info(
            "router ready: "
            + ", ".join(f"{role}={len(v)}" for role, v in sorted(self._by_role.items()))
        )

    # --- rules (06 §4) ------------------------------------------------------

    def role_for(
        self,
        task_text: str,
        step: int,
        *,
        failures: int = 0,
        needs_image: bool = False,
    ) -> str:
        if needs_image and self.has("vision"):
            return "vision"
        if failures >= 2 and self.has("reasoning"):
            return "reasoning"  # recovery after 2 failures
        if step == 0 and self.is_complex(task_text) and self.has("reasoning"):
            return "reasoning"  # complex task: reasoning plans, then fast executes
        if self._mentions(task_text, CODING_KEYWORDS) and self.has("coding"):
            return "coding"
        if self.has("fast"):
            return "fast"
        for role in ("reasoning", "coding", "vision"):  # no fast model configured
            if self.has(role):
                return role
        return next(iter(self._by_role), "")

    def pick(
        self,
        task_text: str,
        step: int,
        last_result: object = None,  # reserved: router may inspect tool output (06 §2)
        *,
        failures: int = 0,
        needs_image: bool = False,
        role: str | None = None,
        escalate: bool = False,
    ) -> ModelEntry | None:
        """Primary model for this step, or None when nothing is configured."""
        if needs_image and self.has("vision"):
            role = "vision"
        elif escalate and self.has("reasoning"):
            role = "reasoning"
        if role is None or not self.has(role):
            role = self.role_for(task_text, step, failures=failures, needs_image=needs_image)
        entries = self._by_role.get(role) or next(iter(self._by_role.values()), [])
        if not entries:
            log.error("models.json has no usable entries")
            return None
        entry = entries[0]
        if last_result is not None:
            log.debug(f"pick role={role} step={step} (last_result present)")
        return entry

    def fallback_chain(self, entry: ModelEntry) -> list[ModelEntry]:
        """entry + its models.json fallbacks (skipping unknown/placeholder names)."""
        chain: list[ModelEntry] = []
        for name in entry.fallbacks:
            alt = self._by_name.get(name)
            if alt is None:
                log.warning(f"fallback '{name}' for '{entry.name}' not in models.json")
            elif alt is not entry and alt not in chain:
                chain.append(alt)
        for alt in self._by_role.get(entry.task, []):
            across = entry.provider or alt.provider or entry.base_url != alt.base_url
            if alt is not entry and alt not in chain and across:
                chain.append(alt)
        return chain

    # --- helpers ------------------------------------------------------------

    @staticmethod
    def is_complex(task_text: str) -> bool:
        text = (task_text or "").lower()
        return len(task_text or "") > COMPLEX_MIN_CHARS or any(k in text for k in COMPLEX_KEYWORDS)

    @staticmethod
    def _mentions(text: str, keywords: tuple[str, ...]) -> bool:
        lowered = (text or "").lower()
        return any(k in lowered for k in keywords)

    def has(self, role: str) -> bool:
        return bool(self._by_role.get(role))

    def get(self, name: str) -> ModelEntry | None:
        return self._by_name.get(name)
