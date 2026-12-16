from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


ProfileId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
CheckId = Literal["http.health", "asgi.health", "redis.ping", "ws.public", "ws.direct"]


class State(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    SKIPPED = "skipped"
    ERROR = "error"


class Reason(StrEnum):
    OK = "ok"
    REDIRECT = "redirect"
    DENIED = "denied"
    STATUS = "unexpected_status"
    TIMEOUT = "timeout"
    CONNECTION = "unreachable"
    TLS = "tls"
    AUTH = "auth"
    PROTOCOL = "protocol"
    MISSING = "not_configured"
    INTERNAL = "internal"
    DEADLINE = "deadline"


class CheckResult(Frozen):
    id: CheckId
    state: State
    reason: Reason
    status: int | None = None
    duration_ms: int = 0


class CheckTarget(Frozen):
    id: CheckId
    url: str = Field(repr=False, exclude=True)
    expected_status: int = 200
    origin: str | None = None

    def result(self, reason: Reason, status: int | None = None) -> CheckResult:
        return CheckResult(
            id=self.id,
            state=State.PASS if reason == Reason.OK else State.FAIL,
            reason=reason,
            status=status,
        )


class Finding(Frozen):
    code: str
    severity: Literal["info", "warning", "error"]
    check_ids: tuple[CheckId, ...]
    observation: str
    interpretation: str
    next_step: str


class RunReport(Frozen):
    schema_version: Literal[1] = 1
    run_id: UUID
    profile_id: ProfileId
    timestamp: datetime
    duration_ms: int
    config_fingerprint: str
    checks: tuple[CheckResult, ...]
    findings: tuple[Finding, ...]
    status: State

    @property
    def exit_code(self) -> int:
        return {State.PASS: 0, State.FAIL: 1, State.ERROR: 3}[self.status]
