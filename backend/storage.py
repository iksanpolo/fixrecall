import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Storage:
    def __init__(self, path: str | Path):
        if str(path) == ":memory:":
            raise ValueError("Use a file-backed SQLite database")
        self.path = path
        with self.transaction() as db:
            db.executescript(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )

    @contextmanager
    def transaction(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
