import ssl

import httpx
import pytest

from deploy_doctor.checks.http import run
from deploy_doctor.models import CheckTarget


@pytest.mark.parametrize(
    "response,reason",
    [
        (204, "ok"),
        (503, "unexpected_status"),
        (302, "redirect"),
        (403, "denied"),
        (httpx.ConnectError("secret"), "unreachable"),
        (httpx.ReadTimeout("secret"), "timeout"),
        (ssl.SSLError(), "tls"),
    ],
)
async def test_request(response, reason):
    calls = []

    def respond(request):
        calls.append((request.method, str(request.url)))
        if isinstance(response, Exception):
            raise response
        return httpx.Response(
            response, headers={"location": "http://other.test"}, text="secret"
        )

    target = CheckTarget(
        id="http.health", url="https://host.test/health", expected_status=204
    )
    result = await run(target, 3, transport=httpx.MockTransport(respond))
    assert calls == [("GET", target.url)]
    assert result.reason == reason
    assert "secret" not in result.model_dump_json()
