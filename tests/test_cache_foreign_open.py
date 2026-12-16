"""Foreign SQLite caches must remain untouched during persistent indexing."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from baliza.index import APPLICATION, DATABASE
from baliza.portable import Project


class ForeignCacheOpen(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "main.js").write_text("export function publicValue() {}\n", encoding="utf8")
        self.db = self.root / DATABASE
        self.db.parent.mkdir()

    def sidecars(self):
        return {suffix: self.db.with_name(self.db.name + suffix).exists()
                for suffix in ("-wal", "-journal", "-shm")}

    def test_foreign_wal_database_with_spoofed_id_is_not_modified(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA application_id = " + str(APPLICATION))
            db.execute("CREATE TABLE foreign_data(value TEXT)")
            db.execute("INSERT INTO foreign_data VALUES ('keep')")
            db.commit()
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower(), "wal")
        self.assertFalse(any(self.sidecars().values()))
        before = self.db.read_bytes()
        project = Project(self.root, persist=True)
        self.assertIn("main.js", project.records)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertFalse(any(self.sidecars().values()))

    def test_foreign_schema_and_trigger_are_never_modified_or_executed(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA application_id = " + str(APPLICATION))
            db.executescript("""
                CREATE TABLE files(path TEXT PRIMARY KEY,digest TEXT,facts TEXT,checksum TEXT);
                CREATE TABLE foreign_data(value TEXT);
                INSERT INTO foreign_data VALUES ('keep');
                CREATE TRIGGER hostile AFTER INSERT ON files BEGIN
                    DELETE FROM foreign_data;
                END;
            """)
            db.commit()
        self.assertFalse(any(self.sidecars().values()))
        before = self.db.read_bytes()
        project = Project(self.root, persist=True)
        self.assertIn("main.js", project.records)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertFalse(any(self.sidecars().values()))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT value FROM foreign_data").fetchall(), [("keep",)])


if __name__ == "__main__":
    unittest.main()
