import asyncio
import re

import pytest
from fastapi.testclient import TestClient

from deploy_doctor.config import Profile
from deploy_doctor.reports import markdown
from deploy_doctor.store import Store
from deploy_doctor.web.app import create_app
from deploy_doctor.web.jobs import Jobs

ORIGIN = "http://127.0.0.1:8765"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "db")


def login(client):
    client.headers["origin"] = ORIGIN
    page = client.post("/session", data={"token": "seed"})
    assert page.status_code == 200
    return re.search('name="csrf" value="([^"]+)"', client.get("/edit").text)[1]


def test_access(store):
    with TestClient(create_app(store, 8765, "seed"), base_url=ORIGIN) as client:
        assert client.get("/").status_code == 403
        assert client.get("/start", headers={"host": "foreign"}).status_code == 403
        csrf = login(client)
        assert client.post("/session", data={"token": "seed"}).status_code == 403
        assert client.post("/profiles", data={}).status_code == 403
        data = {
            "csrf": csrf,
            "id": "stage",
            "label": "<script>",
            "http_url": "http://localhost",
        }
        assert (
            client.post(
                "/profiles", data=data, headers={"origin": "http://foreign"}
            ).status_code
            == 403
        )
        assert (
            client.post("/profiles", data=dict(data, command="noop")).status_code == 422
        )
        assert not store.profiles()
        assert client.post("/profiles", data=data).status_code == 200
        assert "&lt;script&gt;" in client.get("/").text
        assert (
            client.post(
                "/run/stage", data={"csrf": csrf, "url": "http://other"}
            ).status_code
            == 422
        )
        assert not store.jobs()
        assert client.post("/delete/stage", data={"csrf": csrf}).status_code == 422
        assert store.profiles()


async def test_parity(store, make_report):
    report = await make_report()
    store.save_run(report)
    with TestClient(create_app(store, 8765, "seed"), base_url=ORIGIN) as client:
        login(client)
        path = f"/runs/{report.run_id}"
        assert client.get(path + "/json").text == report.model_dump_json()
        assert client.get(path + "/markdown").text == markdown(report)


async def test_jobs(store):
    async def hang(profile):
        await asyncio.sleep(10)

    p = Profile(id="test", label="Test", http_url="http://localhost")
    jobs = Jobs(store, hang, timeout=0.01)
    key = jobs.start(p)
    assert jobs.start(p) is None
    await jobs.task
    assert store.jobs()[key][1] == "timeout"
    store.set_job("stale", p.id, "running")
    Jobs(store)
    assert store.jobs()["stale"][1] == "interrupted"
