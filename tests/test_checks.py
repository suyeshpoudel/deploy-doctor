import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from redis.exceptions import AuthenticationError, NoPermissionError, TimeoutError
from websockets.asyncio.server import serve

from deploy_doctor.checks import redis, websocket
from deploy_doctor.models import CheckTarget


@pytest.mark.parametrize(
    "failure,reason",
    [
        (AuthenticationError(), "auth"),
        (NoPermissionError(), "auth"),
        (TimeoutError(), "timeout"),
        (None, "ok"),
    ],
)
async def test_ping(failure, reason):
    client = AsyncMock()
    client.ping.side_effect = failure
    with patch.object(redis, "Redis", return_value=client) as create:
        result = await redis.run(
            CheckTarget(id="redis.ping", url="rediss://localhost"), 1
        )
    assert result.reason == reason
    client.ping.assert_awaited_once()
    client.aclose.assert_awaited_once()
    assert create.call_args.kwargs["ssl_check_hostname"]
    assert create.call_args.kwargs["ssl_cert_reqs"] == "required"


@pytest.mark.parametrize(
    "status,reason", [(101, "ok"), (302, "redirect"), (403, "denied")]
)
async def test_single_handshake(status, reason):
    paths = []
    frames = []
    closed = asyncio.Event()

    def respond(conn, request):
        paths.append(request.path)
        if status != 101:
            reply = conn.respond(status, "SECRET")
            reply.headers["Location"] = "/other"
            return reply

    async def handler(conn):
        async for frame in conn:
            frames.append(frame)
        closed.set()

    async with serve(handler, "127.0.0.1", 0, process_request=respond) as server:
        port = server.sockets[0].getsockname()[1]
        result = await websocket.run(
            CheckTarget(id="ws.public", url=f"ws://127.0.0.1:{port}/health"), 1
        )
        if status == 101:
            await asyncio.wait_for(closed.wait(), 1)
    assert result.reason == reason and result.status == status
    assert paths == ["/health"] and not frames
    assert "SECRET" not in result.model_dump_json()
