from urllib.parse import unquote, urlsplit

from redis import exceptions as errors
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from ..models import CheckResult, CheckTarget, Reason
from .http import is_tls


async def run(target: CheckTarget, timeout_s: float) -> CheckResult:
    parts = urlsplit(target.url)
    assert parts.hostname
    client = Redis(
        host=parts.hostname,
        port=parts.port or 6379,
        db=int(parts.path[1:] or 0),
        username=unquote(parts.username) if parts.username else None,
        password=unquote(parts.password) if parts.password else None,
        ssl=parts.scheme == "rediss",
        ssl_check_hostname=True,
        ssl_cert_reqs="required",
        socket_timeout=timeout_s,
        socket_connect_timeout=timeout_s,
        retry=Retry(NoBackoff(), 0),
        lib_name=None,
        lib_version=None,
    )
    try:
        return target.result(Reason.OK if await client.ping() else Reason.PROTOCOL)
    except (
        errors.AuthenticationError,
        errors.AuthorizationError,
        errors.NoPermissionError,
    ):
        return target.result(Reason.AUTH)
    except (errors.TimeoutError, TimeoutError):
        return target.result(Reason.TIMEOUT)
    except (errors.ConnectionError, OSError) as exc:
        return target.result(Reason.TLS if is_tls(exc) else Reason.CONNECTION)
    except errors.RedisError:
        return target.result(Reason.PROTOCOL)
    finally:
        await client.aclose()
