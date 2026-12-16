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
        assert db.execute("SELECT version FROM migrations").fetchall() == [(1,)]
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
