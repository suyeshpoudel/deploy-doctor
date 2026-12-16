import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .models import RunReport


class HistoryError(Exception):
    pass


def migrate(db: sqlite3.Connection) -> None:
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='migrations'"
    ).fetchone():
        if db.execute("SELECT max(version) FROM migrations").fetchone() != (1,):
            raise HistoryError(
                "Unsupported history version. Use a compatible Deploy Doctor release."
            )
        return
    db.execute("BEGIN IMMEDIATE")
    db.execute("CREATE TABLE IF NOT EXISTS migrations(version INTEGER PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS runs(
        id TEXT PRIMARY KEY,profile_id TEXT NOT NULL,started TEXT NOT NULL,report TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS recent ON runs(profile_id,started DESC)")
    db.execute("INSERT OR IGNORE INTO migrations VALUES (?)", (1,))
    db.commit()


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or Path.home() / ".deploy-doctor" / "history.sqlite3"

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.path.exists():
                self.path.touch(mode=0o600)
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                migrate(db)
                yield db
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise HistoryError(
                "Cannot access local history. Check permissions and locks, back up the database, then restore a valid copy or use --no-save."
            ) from exc

    def save_run(self, report: RunReport) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO runs(id,profile_id,started,report) VALUES(?,?,?,?)",
                (
                    str(report.run_id),
                    report.profile_id,
                    report.timestamp.isoformat(timespec="microseconds"),
                    report.model_dump_json(),
                ),
            )
            db.execute(
                """DELETE FROM runs WHERE id IN (
                SELECT id FROM runs WHERE profile_id=? ORDER BY started DESC,rowid DESC LIMIT -1 OFFSET ?)""",
                (report.profile_id, 100),
            )

    def get_run(self, run_id: str) -> RunReport | None:
        with self.connection() as db:
            row = db.execute("SELECT report FROM runs WHERE id=?", (run_id,)).fetchone()
            return RunReport.model_validate_json(row[0]) if row else None

    def list_runs(
        self, profile_id: str | None = None, limit: int = 50
    ) -> list[RunReport]:
        with self.connection() as db:
            rows = db.execute(
                """SELECT report FROM runs WHERE (? IS NULL OR profile_id=?)
                ORDER BY started DESC,rowid DESC LIMIT ?""",
                (profile_id, profile_id, max(0, limit)),
            )
            return [RunReport.model_validate_json(row[0]) for row in rows]

    def delete_run(self, run_id: str) -> bool:
        with self.connection() as db:
            return db.execute("DELETE FROM runs WHERE id=?", (run_id,)).rowcount == 1
