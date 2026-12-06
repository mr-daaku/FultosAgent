"""core/errors.py — shared error types (03 §10 error handling policy).

Tools never raise these out of `run()`; they return `ToolResult(ok=False)`.
These are for core/brain/channels to signal control-flow conditions.
"""

from __future__ import annotations


class FultosError(Exception):
    """Base class for all FultosAgent errors."""

    code: str = "error"


class ToolTimeoutError(FultosError):
    """A tool exceeded its `timeout_s` budget."""

    code = "tool_timeout"


class GateDeniedError(FultosError):
    """security.gate refused the call (deny, disabled tool, blocklist)."""

    code = "gate_denied"


class TaskCancelledError(FultosError):
    """Task was cancelled/stopped (kill switch, /stop, API cancel)."""

    code = "task_cancelled"


class TaskPausedError(FultosError):
    """Task hit the pause flag and should resume later."""

    code = "task_paused"


class SingleInstanceError(FultosError):
    """Another FultosAgent instance already holds the mutex."""

    code = "single_instance"


class AuthError(FultosError):
    """Caller failed owner authentication."""

    code = "auth_denied"


class ChannelError(FultosError):
    """Channel (Telegram/voice) transport failure — degrade, don't crash."""

    code = "channel_error"


class LLMError(FultosError):
    """Every model in the fallback chain failed (429/5xx/timeout/401)."""

    code = "llm_error"
