import asyncio
from collections.abc import Awaitable, Callable
from uuid import uuid4

from ..config import Profile
from ..models import RunReport
from ..runner import run_profile
from ..store import Store


class Jobs:
    def __init__(
        self,
        store: Store,
        run: Callable[[Profile], Awaitable[RunReport]] = run_profile,
        timeout: float = 23,
    ):
        self.store = store
        self.run = run
        self.timeout = timeout
        self.task: asyncio.Task[None] | None = None
        for key, (profile, state) in store.jobs().items():
            if state == "running":
                store.set_job(key, profile, "interrupted")

    def start(self, profile: Profile) -> str | None:
        if self.task and not self.task.done():
            return None
        key = str(uuid4())
        self.store.set_job(key, profile.id, "running")
        self.task = asyncio.create_task(self._execute(key, profile))
        return key

    async def _execute(self, key: str, profile: Profile) -> None:
        from uuid import UUID

        try:
            async with asyncio.timeout(self.timeout):
                report = await self.run(profile)
                self.store.save_run(report.model_copy(update={"run_id": UUID(key)}))
            return
        except TimeoutError:
            state = "timeout"
        except asyncio.CancelledError:
            state = "interrupted"
        except Exception:  # noqa: BLE001 - never expose probe exceptions
            state = "failed"
        self.store.set_job(key, profile.id, state)
