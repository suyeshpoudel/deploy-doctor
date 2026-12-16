import pytest

from deploy_doctor.models import CheckResult
from deploy_doctor.rules import derive_findings


def result(key, state):
    return CheckResult(
        id=key,
        state=state,
        reason={"pass": "ok", "fail": "unreachable", "skipped": "not_configured"}[
            state
        ],
    )


@pytest.mark.parametrize(
    "direct,comparable,split",
    [
        ("pass", True, True),
        ("pass", False, False),
        ("fail", True, False),
        ("skipped", False, False),
    ],
)
def test_ws(direct, comparable, split):
    checks = [
        result("http.health", "pass"),
        result("ws.public", "fail"),
        result("ws.direct", direct),
        result("asgi.health", "fail"),
    ]
    findings = derive_findings(checks, comparable)
    codes = {f.code for f in findings}
    assert ("ws.paths_differ" in codes) == split
    assert ("ws.unverified" in codes) == (direct == "skipped")
    assert "asgi.health.unreachable" in codes
    assert "ws.public.unreachable" in codes
    if direct == "fail":
        assert "ws.direct.unreachable" in codes
