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


async def test_bad_location_is_still_a_redirect():
    def respond(request):
        return httpx.Response(302, headers={"location": "https://example.test:bad"})

    result = await run(
        CheckTarget(id="http.health", url="https://host.test/"),
        1,
        transport=httpx.MockTransport(respond),
    )
    assert result.reason == "redirect" and result.status == 302
