"""brain/llm_client.py — retries, timeout, streaming, tool calls (06 §1, 13 §1).

The brain's single entry point to any LLM: routes via `ModelRouter`, fails over the
models.json `fallbacks` chain on API errors/timeouts, accumulates token usage into
`tasks.tokens_in/out` (04 §1), and logs every call to `logs/brain.log`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextvars import ContextVar

from fultos.brain.model_router import ModelRouter
from fultos.core.config import ConfigError, ModelEntry
from fultos.core.errors import LLMError
from fultos.core.logger import get_logger
from fultos.integrations.openai_compat import ChatReply, CompatClient, Usage
from fultos.security.secrets import redact
from fultos.utils import paths

log = get_logger("brain")


class LLMClient:
    """Chat with routing + fail-over. `on_delta` receives streamed text chunks."""

    def __init__(self, router: ModelRouter | None = None) -> None:
        self.router = router if router is not None else ModelRouter()
        self._config_path = paths.MODELS_FILE if router is None else None
        self._revision = self._config_path.stat().st_mtime_ns if self._config_path else None
        self._clients: dict[str, CompatClient] = {}
        self._usage: ContextVar[Usage | None] = ContextVar("model_usage", default=None)

    @property
    def usage(self) -> Usage:
        usage = self._usage.get()
        if usage is None:
            usage = Usage()
            self._usage.set(usage)
        return usage

    async def begin_task(self) -> None:
        self.reset_usage()
        if self._config_path is None:
            return
        try:
            revision = self._config_path.stat().st_mtime_ns
            if revision == self._revision:
                return
            router = ModelRouter()
        except (ConfigError, OSError) as exc:
            log.warning(f"Could not reload model settings: {exc}")
            return
        self.router, self._revision = router, revision

    async def close(self) -> None:
        clients, self._clients = self._clients, {}
        await asyncio.gather(
            *(client.close() for client in clients.values()), return_exceptions=True,
        )

    def client_for(self, entry: ModelEntry) -> CompatClient:
        key = entry.model_dump_json()
        if key not in self._clients:
            self._clients[key] = CompatClient(entry)  # may raise ConfigError: missing key
        return self._clients[key]

    async def chat(
        self,
        messages: list[dict],
        *,
        task_text: str = "",
        step: int = 0,
        tools: list[dict] | None = None,
        failures: int = 0,
        needs_image: bool = False,
        on_delta: Callable[[str], None] | None = None,
        role: str | None = None,
        temperature: float | None = None,
        budget_s: float | None = None,
        preferred_model: str = "",
        json_mode: bool = False,
        escalate: bool = False,
    ) -> ChatReply:
        """Route → try primary → fail over `fallbacks` → raise LLMError if all fail."""
        primary = self.router.get(preferred_model) or self.router.pick(
            task_text, step, failures=failures, needs_image=needs_image,
            role=role, escalate=escalate,
        )
        if primary is None:
            raise LLMError("models.json has no usable entries — run main.py --check")
        chain = [primary, *self.router.fallback_chain(primary)]
        if needs_image:
            chain = [entry for entry in chain if entry.supports_vision]
            if not chain:
                raise LLMError("No configured Vision model accepts images.")
        errors: list[str] = []
        clock = asyncio.get_running_loop().time
        deadline = clock() + budget_s if budget_s is not None else None
        for index, entry in enumerate(chain):
            if entry.is_placeholder:
                errors.append(f"{entry.name}: model_id is still a placeholder")
                log.warning(f"skip '{entry.name}': placeholder model_id in models.json")
                continue
            try:
                # A slow primary must leave time for the configured fallbacks.
                weights = [1 if model.task == primary.task else 2 for model in chain[index:]]
                allowance = None if deadline is None else (deadline - clock()) * weights[0] / sum(
                    weights
                )
                async with asyncio.timeout(allowance):
                    reply = await self.client_for(entry).chat(
                        messages, tools, on_delta=on_delta, temperature=temperature,
                        json_mode=json_mode, thinking=False if entry.task == "fast" else None,
                    )
            except Exception as exc:  # noqa: BLE001 — fail over, then report all errors
                errors.append(redact(f"{entry.name}: {type(exc).__name__}: {exc}"))
                log.warning(f"{entry.name} failed → next in chain: {errors[-1]}")
                continue
            self._record(entry, reply, step)
            reply.route = entry.name
            return reply
        raise LLMError("all models failed — " + " | ".join(errors))

    def _record(self, entry: ModelEntry, reply: ChatReply, step: int) -> None:
        self.usage.tokens_in += reply.usage.tokens_in
        self.usage.tokens_out += reply.usage.tokens_out
        log.info(
            f"chat ok model={entry.name} step={step} "
            f"in={reply.usage.tokens_in} out={reply.usage.tokens_out} "
            f"ms={reply.latency_ms:.0f} tools={len(reply.tool_calls)} "
            f"finish={reply.finish_reason} reasoning_tokens={reply.reasoning_tokens}"
        )

    def reset_usage(self) -> Usage:
        """Start-of-task counter reset; returns the previous totals."""
        previous = Usage(self.usage.tokens_in, self.usage.tokens_out)
        self._usage.set(Usage())
        return previous
