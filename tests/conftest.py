import pytest

from deploy_doctor.config import Profile
from deploy_doctor.models import Reason
from deploy_doctor.runner import run_profile


@pytest.fixture
def make_report(monkeypatch):
    monkeypatch.setenv("CACHE", "rediss://user:SECRET@private.test:6380/0")

    async def build(profile_id="stage", url="https://private.test/health"):
        profile = Profile(
            id=profile_id,
            label="<script>SECRET</script>",
            http_url=url,
            redis_env="CACHE",
        )

        async def success(target, timeout):
            return target.result(Reason.OK)

        return await run_profile(profile, dict.fromkeys(profile.targets(), success))

    return build
