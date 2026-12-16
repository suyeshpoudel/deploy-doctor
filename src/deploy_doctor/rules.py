from collections.abc import Sequence

from .models import CheckId, CheckResult, Finding, Reason, State

INPUTS: dict[CheckId, str] = {
    "http.health": "http_url",
    "asgi.health": "asgi_url",
    "redis.ping": "redis_url or redis_env",
    "ws.public": "ws_url",
    "ws.direct": "direct_ws_url",
}

ADVICE = {
    Reason.CONNECTION: (
        "The endpoint was unreachable from this machine.",
        "Verify the address and run from the intended host.",
    ),
    Reason.TIMEOUT: (
        "No usable response arrived within the deadline.",
        "Check connectivity and latency from this machine.",
    ),
    Reason.TLS: (
        "TLS negotiation or certificate verification failed.",
        "Check the hostname and certificate chain.",
    ),
    Reason.AUTH: (
        "Redis was reached but authentication or policy blocked PING.",
        "Verify the configured credentials and PING permission.",
    ),
    Reason.REDIRECT: (
        "The route redirected the request.",
        "Configure the intended health route directly.",
    ),
    Reason.DENIED: (
        "The route denied access.",
        "Check access requirements and Origin policy.",
    ),
    Reason.STATUS: (
        "The endpoint returned an unexpected status.",
        "Check the route and its expected response.",
    ),
    Reason.PROTOCOL: (
        "The service did not complete the expected protocol.",
        "Verify the endpoint type and service configuration.",
    ),
    Reason.DEADLINE: (
        "The overall deadline interrupted diagnostics.",
        "Rerun from the deployment host.",
    ),
    Reason.INTERNAL: (
        "The check could not finish.",
        "Verify local configuration and rerun.",
    ),
}


def derive_findings(
    results: Sequence[CheckResult], comparable_ws: bool
) -> list[Finding]:
    findings = []
    states = {r.id: r.state for r in results}
    for r in results:
        if r.state == State.PASS:
            continue
        if r.state == State.SKIPPED:
            meaning, step = (
                "This layer was not tested.",
                f"Configure {INPUTS[r.id]} to include it.",
            )
        else:
            meaning, step = ADVICE[r.reason]
        evidence = f" (HTTP {r.status})" if r.status else ""
        findings.append(
            Finding(
                code=f"{r.id}.{r.reason}",
                severity="info" if r.state == State.SKIPPED else "error",
                check_ids=(r.id,),
                observation=f"{r.id} {r.reason}{evidence}",
                interpretation=meaning,
                next_step=step,
            )
        )
    if states.get("ws.public") == State.FAIL:
        if (
            comparable_ws
            and states.get("http.health") == states.get("ws.direct") == State.PASS
        ):
            findings.append(
                Finding(
                    code="ws.paths_differ",
                    severity="warning",
                    check_ids=("http.health", "ws.public", "ws.direct"),
                    observation="HTTP and direct upgrade passed. Public upgrade failed.",
                    interpretation="The comparable WebSocket paths behave differently.",
                    next_step="Inspect routing, proxy configuration and edge policy.",
                )
            )
        elif states.get("ws.direct") not in (State.PASS, State.FAIL):
            findings.append(
                Finding(
                    code="ws.unverified",
                    severity="info",
                    check_ids=("ws.public",),
                    observation="No direct handshake result is available.",
                    interpretation="The proxy versus application split is unverified.",
                    next_step="Test an equivalent direct route on the host.",
                )
            )
    if states.get("http.health") == State.PASS and all(
        r.state in (State.PASS, State.SKIPPED) for r in results
    ):
        findings.append(
            Finding(
                code="configured.passed",
                severity="info",
                check_ids=tuple(r.id for r in results if r.state == State.PASS),
                observation="Configured checks passed.",
                interpretation="Application behavior, channel-layer use and message delivery remain untested.",
                next_step="Verify delivery with two test clients.",
            )
        )
    return findings
