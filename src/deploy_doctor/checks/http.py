import ssl

import httpx

from ..models import CheckResult, CheckTarget, Reason


def rejected(status: int) -> Reason:
    if 300 <= status < 400:
        return Reason.REDIRECT
    if status in (401, 403):
        return Reason.DENIED
    return Reason.STATUS


def is_tls(exc: BaseException | None) -> bool:
    while exc:
        if isinstance(exc, ssl.SSLError):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


async def discard_location(response: httpx.Response) -> None:
    # HTTPX otherwise parses a follow-up URL even when redirects are disabled.
    response.headers.pop("location", None)


async def run(
    target: CheckTarget,
    timeout_s: float,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CheckResult:
    try:
        async with (
            httpx.AsyncClient(
                transport=transport,
                timeout=timeout_s,
                trust_env=False,
                follow_redirects=False,
                event_hooks={"response": [discard_location]},
            ) as client,
            client.stream("GET", target.url) as response,
        ):
            status = response.status_code
            return target.result(
                Reason.OK if status == target.expected_status else rejected(status),
                status,
            )
    except httpx.TimeoutException:
        return target.result(Reason.TIMEOUT)
    except (httpx.TransportError, ssl.SSLError) as exc:
        return target.result(Reason.TLS if is_tls(exc) else Reason.CONNECTION)
