import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest

from deploy_doctor.store import HistoryError, Store


async def test_history(tmp_path, make_report):
    path = tmp_path / "private" / "history.sqlite3"
    store = Store(path)
    first = await make_report()
    second = await make_report("other")
    assert store.get_run(str(uuid4())) is None
    store.save_run(first)
    store.save_run(second)
    for _ in range(100):
        latest = await make_report()
        store.save_run(latest)
    assert not path.stat().st_mode & 0o077
    assert not path.parent.stat().st_mode & 0o077
    assert store.get_run(str(first.run_id)) is None
    assert len(store.list_runs("stage", 110)) == 100
    assert store.list_runs("other") == [second]
    assert store.list_runs(None, 1) == [latest]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version FROM migrations").fetchall() == [(1,), (2,)]
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM runs")
        assert Store(path).get_run(str(latest.run_id)) == latest
    assert store.delete_run(str(latest.run_id))
    assert store.get_run(str(latest.run_id)) is None
    for marker in (b"SECRET", b"private.test", b"<script>"):
        assert marker not in path.read_bytes()


def test_corruption(tmp_path):
    path = tmp_path / "broken"
    path.write_bytes(b"not sqlite")
    with pytest.raises(HistoryError, match="back up"):
        Store(path).list_runs(None)
    assert path.read_bytes() == b"not sqlite"


async def test_profile_settings_and_migration(tmp_path, make_report):
    from deploy_doctor.config import Profile

    store = Store(tmp_path / "history")
    report = await make_report()
    store.save_run(report)
    with closing(sqlite3.connect(store.path)) as db:
        for table in ("profiles", "settings", "jobs"):
            db.execute(f"DROP TABLE IF EXISTS {table}")
        db.execute("DELETE FROM migrations WHERE version>1")
        db.commit()
    profile = Profile(
        id="stage", label="Stage", http_url="http://localhost", redis_env="CACHE"
    )
    store.save_profile(profile)
    assert store.profiles() == {"stage": profile}
    assert b"SECRET" not in store.path.read_bytes()
    assert store.get_run(str(report.run_id)) == report
    store.set_retention(1)
    store.save_run(await make_report())
    assert len(store.list_runs()) == 1
    store.delete_profile("stage")
    assert not store.profiles() and store.list_runs()
    store.clear_history()
    assert not store.list_runs()
