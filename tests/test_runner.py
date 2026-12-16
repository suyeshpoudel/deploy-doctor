import asyncio

from deploy_doctor.config import Profile
from deploy_doctor.models import Reason
from deploy_doctor.runner import run_profile

profile = Profile(id="prod", label="Production", http_url="http://localhost")


async def test_optional():
    async def success(target, timeout):
        return target.result(Reason.OK)

    report = await run_profile(profile, {"http.health": success})
    assert report.exit_code == 0
    assert [r.state for r in report.checks] == ["pass"] + ["skipped"] * 4
    assert "application" in report.findings[-1].interpretation.lower()


async def test_priority_and_order():
    seen = []

    async def probe(target, timeout):
        seen.append(target.id)
        if target.id == "http.health":
            raise RuntimeError("SECRET")
        return target.result(Reason.AUTH)

    configured = profile.model_copy(
        update={"redis_url": "redis://localhost", "ws_url": "ws://localhost"}
    )
    report = await run_profile(configured, dict.fromkeys(configured.targets(), probe))
    assert seen == ["http.health", "redis.ping", "ws.public"]
    assert report.exit_code == 1 and "SECRET" not in report.model_dump_json()
    assert (await run_profile(profile, {"http.health": probe})).exit_code == 3


async def test_deadlines():
    async def hang(target, timeout):
        await asyncio.sleep(10)

    registry = {"http.health": hang}
    report = await run_profile(profile, registry, timeout_s=0.01)
    assert report.exit_code == 1 and report.checks[0].reason == "timeout"
    report = await run_profile(profile, registry, overall_s=0.01)
    assert report.exit_code == 3 and report.checks[0].reason == "deadline"
