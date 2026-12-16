import ssl

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.typing import Origin

from ..models import CheckResult, CheckTarget, Reason
from .http import rejected


class SingleHandshake(connect):
    """Return the original exception so websockets never follows Location."""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


async def run(target: CheckTarget, timeout_s: float) -> CheckResult:
    try:
        async with SingleHandshake(
            target.url,
            origin=Origin(target.origin) if target.origin else None,
            proxy=None,
            open_timeout=timeout_s,
            close_timeout=min(timeout_s, 0.5),
            ping_interval=None,
            compression=None,
        ):
            return target.result(Reason.OK, 101)
    except InvalidStatus as exc:
        status = exc.response.status_code
        return target.result(rejected(status), status)
    except TimeoutError:
        return target.result(Reason.TIMEOUT)
    except ssl.SSLError:
        return target.result(Reason.TLS)
    except OSError:
        return target.result(Reason.CONNECTION)
    except WebSocketException:
        return target.result(Reason.PROTOCOL)
