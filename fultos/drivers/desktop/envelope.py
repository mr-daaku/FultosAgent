"""The agent-desktop JSON protocol and safe recovery hints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

ADVICE = {
    "STALE_REF": "Refresh the snapshot before selecting a new ref.",
    "AMBIGUOUS_TARGET": "Choose a window from the returned candidates.",
    "POLICY_DENIED": "Respect the backend policy denial.",
    "PERM_DENIED": "Windows refused access to this window.",
    "INVALID_ARGS": "Check the advertised tool arguments.",
}


class Disposition(BaseModel):
    retry: str = "never"


class ErrorInfo(BaseModel):
    code: str
    message: str = ""
    details: Any = None
    disposition: Disposition = Field(default_factory=Disposition)

    @property
    def safe_retry(self) -> bool:
        return self.disposition.retry == "safe"


class Envelope(BaseModel):
    version: str | int
    ok: bool
    command: str
    data: Any = None
    error: ErrorInfo | None = None


def failure(command: str, code: str, message: str) -> Envelope:
    return Envelope(version="", ok=False, command=command, error=ErrorInfo(
        code=code, message=message,
    ))


def parse(stdout: bytes, command: str, exit_code: int) -> Envelope:
    """Parse one JSON object. A failed process can never report success."""
    try:
        envelope = Envelope.model_validate_json(stdout)
    except ValueError:
        code = "EXIT_ERROR" if exit_code else "INVALID_ENVELOPE"
        return failure(command, code, "CLI did not return one valid JSON envelope.")
    if not envelope.ok and envelope.error is None:
        return failure(command, "INVALID_ENVELOPE", "CLI error details are missing.")
    if exit_code and envelope.ok:
        return failure(command, "EXIT_ERROR", f"CLI exited with code {exit_code}.")
    return envelope
