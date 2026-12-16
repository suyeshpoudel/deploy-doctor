import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

from .checks import http, redis, websocket
from .config import Profile, sanitized
from .models import CheckId, CheckResult, CheckTarget, Reason, RunReport, State
from .rules import derive_findings

ProbeRegistry = Mapping[CheckId, Callable[[CheckTarget, float], Awaitable[CheckResult]]]
DEFAULT_PROBES: ProbeRegistry = {
    "http.health": http.run,
    "asgi.health": http.run,
    "redis.ping": redis.run,
    "ws.public": websocket.run,
    "ws.direct": websocket.run,
}


def elapsed(start: float) -> int:
    return int((monotonic() - start) * 1000)


async def measure(
    target: CheckTarget, registry: ProbeRegistry, timeout_s: float, deadline: float
) -> CheckResult:
    start = monotonic()
    remaining = deadline - start
    budget = min(remaining, timeout_s)
    try:
        if budget <= 0:
            raise TimeoutError
        async with asyncio.timeout(budget):
            result = await registry[target.id](target, budget)
    except TimeoutError:
        if remaining <= timeout_s:
            result = CheckResult(
                id=target.id, state=State.ERROR, reason=Reason.DEADLINE
            )
        else:
            result = target.result(Reason.TIMEOUT)
    except Exception:  # noqa: BLE001 - isolate unexpected adapter errors
        # Keep local errors and connection strings out of every output.
        result = CheckResult(id=target.id, state=State.ERROR, reason=Reason.INTERNAL)
    return result.model_copy(update={"duration_ms": elapsed(start)})


async def run_profile(
    profile: Profile,
    registry: ProbeRegistry = DEFAULT_PROBES,
    *,
    timeout_s: float = 3,
    overall_s: float = 20,
) -> RunReport:
    targets = profile.targets()
    settings = profile.model_dump(exclude={"label", "redis_env"})
    redis_target = targets["redis.ping"]
    if redis_target:
        settings["redis_url"] = sanitized(redis_target.url)
    fingerprint = hashlib.sha256(
        json.dumps(settings, sort_keys=True).encode()
    ).hexdigest()
    timestamp = datetime.now(UTC)
    start = monotonic()
    results = []
    for key, target in targets.items():
        if target is None:
            results.append(
                CheckResult(id=key, state=State.SKIPPED, reason=Reason.MISSING)
            )
        else:
            results.append(
                await measure(target, registry, timeout_s, start + overall_s)
            )
    status = State.PASS
    if any(r.state == State.FAIL for r in results):
        status = State.FAIL
    elif results[0].state != State.PASS or any(r.state == State.ERROR for r in results):
        status = State.ERROR
    return RunReport(
        run_id=uuid4(),
        profile_id=profile.id,
        timestamp=timestamp,
        duration_ms=elapsed(start),
        config_fingerprint=fingerprint,
        checks=tuple(results),
        findings=tuple(derive_findings(results, profile.comparable_ws)),
        status=status,
    )
