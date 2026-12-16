import os
import re
import tomllib
from ipaddress import ip_address
from pathlib import Path
from typing import Self
from urllib.parse import unquote, urlsplit

from pydantic import Field, model_validator

from .models import CheckId, CheckTarget, Frozen, ProfileId

TEMPLATE = """# Repeat [[profiles]] with a unique id for each deployment you operate.
[[profiles]]
id = "staging"
label = "Staging"
http_url = "http://127.0.0.1:8000/health/"
# expected_status = 200
# Run on the deployment host for direct loopback checks.
# asgi_url = "http://127.0.0.1:8001/health/"
# redis_env = "REDIS_URL"  # Use this for authenticated Redis, or set redis_url.
# ws_url = "ws://127.0.0.1:8000/ws/health/"
# direct_ws_url = "ws://127.0.0.1:8001/ws/health/"
# origin = "http://127.0.0.1:8000"
# comparable_ws = true  # Only for equivalent routes, Origin and auth context.
"""


def validate_url(
    url: str,
    schemes: tuple[str, ...],
    *,
    direct: bool = False,
    credentials: bool = False,
) -> None:
    parts = urlsplit(url)
    if (
        parts.scheme not in schemes
        or not parts.hostname
        or parts.port == 0
        or any(part in (".", "..") for part in unquote(parts.path).split("/"))
        or any(c in url for c in "?#\\")
        or not url.isprintable()
        or re.search(r"\s", url)
        or ("@" in parts.netloc and not credentials)
        or not re.fullmatch(r"[A-Za-z0-9._:-]+", parts.hostname)
    ):
        raise ValueError("invalid endpoint")
    if (
        direct
        and parts.hostname != "localhost"
        and not ip_address(parts.hostname).is_loopback
    ):
        raise ValueError("direct endpoints require loopback")
    if parts.scheme in ("redis", "rediss") and not re.fullmatch(
        r"(?:/[0-9]*)?", parts.path
    ):
        raise ValueError("invalid Redis database")


class Profile(Frozen):
    id: ProfileId
    label: str = Field(min_length=1, max_length=120)
    http_url: str
    expected_status: int = Field(default=200, ge=100, le=599, strict=True)
    asgi_url: str | None = None
    redis_url: str | None = None
    redis_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    ws_url: str | None = None
    direct_ws_url: str | None = None
    origin: str | None = None
    comparable_ws: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def endpoints(self) -> Self:
        validate_url(self.http_url, ("http", "https"))
        if self.asgi_url is not None:
            validate_url(self.asgi_url, ("http", "https"), direct=True)
        if self.ws_url is not None:
            validate_url(self.ws_url, ("ws", "wss"))
        if self.direct_ws_url is not None:
            validate_url(self.direct_ws_url, ("ws", "wss"), direct=True)
        if self.origin is not None:
            validate_url(self.origin, ("http", "https"))
            if urlsplit(self.origin).path:
                raise ValueError("invalid Origin")
        if self.redis_url is not None:
            if self.redis_env:
                raise ValueError("choose one Redis source")
            validate_url(self.redis_url, ("redis", "rediss"))
        return self

    def targets(self) -> dict[CheckId, CheckTarget | None]:
        redis = self.redis_url
        if self.redis_env:
            redis = os.environ.get(self.redis_env, "")
            validate_url(redis, ("redis", "rediss"), credentials=True)
        urls: dict[CheckId, str | None] = {
            "http.health": self.http_url,
            "asgi.health": self.asgi_url,
            "redis.ping": redis,
            "ws.public": self.ws_url,
            "ws.direct": self.direct_ws_url,
        }
        return {
            key: CheckTarget(
                id=key,
                url=url,
                expected_status=self.expected_status,
                origin=self.origin,
            )
            if url
            else None
            for key, url in urls.items()
        }


class Config(Frozen):
    profiles: tuple[Profile, ...]


def load_profile(path: Path, profile_id: str) -> Profile:
    data = Config.model_validate(tomllib.loads(path.read_text(encoding="utf8")))
    profiles = {p.id: p for p in data.profiles}
    if len(profiles) != len(data.profiles) or profile_id not in profiles:
        raise ValueError("invalid profile id")
    return profiles[profile_id]


def sanitized(url: str) -> str:
    parts = urlsplit(url)
    return parts._replace(netloc=parts.netloc.rsplit("@", 1)[-1]).geturl()
