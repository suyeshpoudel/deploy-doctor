import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .config import Profile
from .models import RunReport


class HistoryError(Exception):
    pass


def migrate(db: sqlite3.Connection) -> None:
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='migrations'"
    ).fetchone():
        version = db.execute("SELECT max(version) FROM migrations").fetchone()
        if version == (2,):
            return
        if version != (1,):
            raise HistoryError(
                "Unsupported history version. Use a compatible Deploy Doctor release."
            )
    db.execute("BEGIN IMMEDIATE")
    db.execute("CREATE TABLE IF NOT EXISTS migrations(version INTEGER PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS runs(
        id TEXT PRIMARY KEY,profile_id TEXT NOT NULL,started TEXT NOT NULL,report TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS recent ON runs(profile_id,started DESC)")
    db.execute("INSERT OR IGNORE INTO migrations VALUES (?)", (1,))
    db.execute(
        "CREATE TABLE IF NOT EXISTS profiles(id TEXT PRIMARY KEY, data TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, state TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, retention INTEGER NOT NULL)"
    )
    db.execute("INSERT OR IGNORE INTO settings VALUES(1,100)")
    db.execute("INSERT OR IGNORE INTO migrations VALUES (2)")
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
                SELECT id FROM runs WHERE profile_id=? ORDER BY started DESC,rowid DESC LIMIT -1 OFFSET (SELECT retention FROM settings WHERE id=1))""",
                (report.profile_id,),
            )

            db.execute("DELETE FROM jobs WHERE id=?", (str(report.run_id),))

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

    def profiles(self) -> dict[str, Profile]:
        with self.connection() as db:
            return {
                key: Profile.model_validate_json(data)
                for key, data in db.execute("SELECT id,data FROM profiles ORDER BY id")
            }

    def save_profile(self, profile: Profile) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO profiles VALUES(?,?)",
                (profile.id, profile.model_dump_json()),
            )

    def delete_profile(self, key: str) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM profiles WHERE id=?", (key,))

    def clear_history(self) -> None:
        with self.connection() as db:
            db.execute("DELETE FROM runs")
            db.execute("DELETE FROM jobs WHERE state!='running'")

    def retention(self) -> int:
        with self.connection() as db:
            return int(
                db.execute("SELECT retention FROM settings WHERE id=1").fetchone()[0]
            )

    def set_retention(self, count: int) -> None:
        if not 1 <= count <= 1000:
            raise ValueError("Choose 1 to 1000 runs.")
        with self.connection() as db:
            db.execute("UPDATE settings SET retention=? WHERE id=1", (count,))
            db.execute(
                """DELETE FROM runs WHERE id IN (
                SELECT id FROM (SELECT id,row_number() OVER (
                PARTITION BY profile_id ORDER BY started DESC,rowid DESC) AS position FROM runs)
                WHERE position>?)""",
                (count,),
            )

    def jobs(self) -> dict[str, tuple[str, str]]:
        with self.connection() as db:
            return {
                key: (profile, state)
                for key, profile, state in db.execute(
                    "SELECT id,profile_id,state FROM jobs"
                )
            }

    def set_job(self, key: str, profile: str, state: str) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (key, profile, state)
            )
