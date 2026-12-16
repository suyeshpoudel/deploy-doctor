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
        single_connection_client=True,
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
        # redis-py's automatic AUTH can retry as the default user on older
        # servers. Authenticate once, on the same connection as SELECT and PING.
        if parts.password is not None or parts.username:
            username = unquote(parts.username) if parts.username else None
            if not await client.auth(unquote(parts.password or ""), username=username):
                return target.result(Reason.AUTH)
        database = int(parts.path[1:] or 0)
        if database and not await client.select(database):
            return target.result(Reason.PROTOCOL)
        return target.result(Reason.OK if await client.ping() else Reason.PROTOCOL)
    except (
        errors.AuthenticationError,
        errors.AuthenticationWrongNumberOfArgsError,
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
