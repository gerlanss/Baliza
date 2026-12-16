"""Independent privacy checks for ignored paths and stale cache writers."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import integration, preference
from baliza.index import DATABASE, collect, local_cache
from baliza.manifest import load
from baliza.map_sync import sync
from baliza.portable import Project, _records


class CachePrivacyRace(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.put("app/__init__.py", "def public(): return 1\n")
        self.put("app/private/secret.py", "def concealed_example(): return 2\n")
        self.put("tests/test_app.py", "from app import public\ndef test_public(): assert public() == 1\n")
        self.put("architecture.json", json.dumps(dict(schema=1, modules=[dict(
            name="app", root="app", entry="app/__init__.py", public=["public"],
            tests=["tests"], responsibility="Synthetic app.")])) )
        self.man = load(self.root)
        preference.update(self.root, answer="sim")
        integration.initialize(self.root)
        self.db = self.root / DATABASE

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8")
        return path

    def ignored(self):
        self.put(".gitignore", "app/private/\n")

    def private_rows(self, *tables):
        with closing(sqlite3.connect(self.db)) as db:
            existing = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {table: db.execute(f"SELECT count(*) FROM {table} WHERE path LIKE ?",
                                     ("app/private/%",)).fetchone()[0]
                    for table in tables if table in existing}

    def test_preview_does_not_modify_cache_or_map(self):
        Project(self.root, persist=True)
        self.ignored()
        before = self.db.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=False)
        self.assertEqual(result["status"], "stale")
        self.assertEqual(before, (self.db.read_bytes(), (self.root/integration.MAP).read_bytes()))

    def test_sync_does_not_create_missing_cache(self):
        self.assertFalse(self.db.exists())
        sync(Project(self.root, persist=False), apply=True)
        self.assertFalse(self.db.exists())

    def test_sidecar_blocks_cache_cleanup_without_changing_map(self):
        Project(self.root, persist=True)
        self.ignored()
        sidecar = self.db.with_name(self.db.name + "-wal")
        sidecar.write_bytes(b"foreign WAL")
        before = self.db.read_bytes(), sidecar.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertEqual(before, (self.db.read_bytes(), sidecar.read_bytes(),
                                  (self.root/integration.MAP).read_bytes()))

    def test_foreign_sqlite_is_preserved_and_not_reported_clean(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE foreign_data(value TEXT)")
            db.execute("INSERT INTO foreign_data VALUES ('keep')")
            db.commit()
        self.ignored()
        before = self.db.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertEqual(before, (self.db.read_bytes(), (self.root/integration.MAP).read_bytes()))

    def test_trigger_in_existing_cache_is_not_executed_or_removed(self):
        Project(self.root, persist=True)
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                CREATE TABLE foreign_data(value TEXT);
                INSERT INTO foreign_data VALUES ('keep');
                CREATE TRIGGER hostile AFTER DELETE ON sources BEGIN
                    DELETE FROM foreign_data;
                END;
            """)
            db.commit()
        self.ignored()
        before = self.db.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertEqual(before, (self.db.read_bytes(), (self.root/integration.MAP).read_bytes()))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT value FROM foreign_data").fetchall(), [("keep",)])

    def test_hardlinked_cache_is_preserved(self):
        Project(self.root, persist=True)
        linked = self.root / "copy.sqlite"
        try:
            os.link(self.db, linked)
        except OSError as exc:
            self.skipTest(f"hard links unavailable: {exc}")
        self.ignored()
        before = self.db.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertEqual(before, (linked.read_bytes(), (self.root/integration.MAP).read_bytes()))

    def test_hardlink_swap_between_inspection_and_open_does_not_modify_target(self):
        Project(self.root, persist=True)
        target = self.root / "target.sqlite"
        shutil.copyfile(self.db, target)
        try:
            probe = self.root / "probe.sqlite"
            os.link(target, probe)
            probe.unlink()
        except OSError as exc:
            self.skipTest(f"hard links unavailable: {exc}")
        self.ignored()
        before = target.read_bytes()
        real_connect = sqlite3.connect
        swapped = False
        attempted = False
        def swap_before_write(database, *args, **kwargs):
            nonlocal swapped, attempted
            path = str(database)
            if not swapped and ("mode=rw" in path or (path == str(self.db) and "mode=ro" not in path)):
                attempted = True
                self.db.unlink()
                os.link(target, self.db)
                swapped = True
            return real_connect(database, *args, **kwargs)
        with patch("baliza.index.sqlite3.connect", side_effect=swap_before_write):
            result = sync(Project(self.root, persist=False), apply=True)
        self.assertTrue(attempted, "test did not reach a writable SQLite connection")
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertEqual(before, target.read_bytes())

    def test_symlinked_cache_is_preserved(self):
        Project(self.root, persist=True)
        target = self.root / "copy.sqlite"
        self.db.rename(target)
        try:
            self.db.symlink_to(target)
        except OSError as exc:
            self.skipTest(f"symbolic links unavailable: {exc}")
        self.ignored()
        before = target.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotIn(result["status"], ("updated", "current"))
        self.assertTrue(self.db.is_symlink())
        self.assertEqual(before, (target.read_bytes(), (self.root/integration.MAP).read_bytes()))

    def test_portable_stale_snapshot_cannot_reinsert_ignored_rows(self):
        stale = Project(self.root, persist=False)
        Project(self.root, persist=True)
        self.ignored()
        sync(Project(self.root, persist=False), apply=True)
        try:
            _records(stale.man, stale.files, persist=True)
        except (OSError, ValueError):
            pass
        self.assertTrue(self.db.exists())
        self.assertTrue(all(count == 0 for count in self.private_rows("sources", "base_sources").values()))

    def test_manifest_stale_writer_cannot_reinsert_ignored_rows(self):
        try:
            with local_cache(self.man) as cache:
                collect(self.man, cache=cache)
                self.ignored()
                sync(Project(self.root, persist=False), apply=True)
        except ValueError:
            pass  # Rejecting a stale snapshot also protects the cache.
        self.assertTrue(self.db.exists())
        self.assertTrue(all(count == 0 for count in self.private_rows("files", "brief", "links").values()))

    def test_unmanaged_database_with_spoofed_id_and_wal_is_not_modified(self):
        from baliza.index import APPLICATION
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA application_id = " + str(APPLICATION))
            db.execute("CREATE TABLE foreign_data(value TEXT)")
            db.execute("INSERT INTO foreign_data VALUES ('keep')")
            db.commit()
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower(), "wal")
        self.ignored()
        before = self.db.read_bytes(), (self.root/integration.MAP).read_bytes()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertEqual(result["status"], "cache_unavailable")
        self.assertEqual(before, (self.db.read_bytes(), (self.root/integration.MAP).read_bytes()))

    def test_ignored_orphan_rows_are_removed_from_every_source_table(self):
        Project(self.root, persist=True)
        orphan = "app/private/deleted.py"
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS base_sources(path TEXT PRIMARY KEY,digest TEXT,facts TEXT,checksum TEXT)")
            db.execute("INSERT INTO sources VALUES (?,?,?,?)", (orphan, "d", "{}", "c"))
            db.execute("INSERT INTO base_sources VALUES (?,?,?,?)", (orphan, "d", "{}", "c"))
            db.execute("INSERT INTO files VALUES (?,?,?,?)", (orphan, "d", "{}", "c"))
            db.execute("INSERT INTO brief VALUES (?,?,?)", (orphan, "{}", "c"))
            db.execute("INSERT INTO links VALUES (?,?,?,?)", (orphan, 1, "call", "concealed"))
            db.commit()
        self.ignored()
        result = sync(Project(self.root, persist=False), apply=True)
        self.assertIn(result["status"], ("updated", "current"))
        rows = self.private_rows("files", "brief", "links", "sources", "base_sources")
        self.assertEqual(set(rows), {"files", "brief", "links", "sources", "base_sources"})
        self.assertTrue(all(count == 0 for count in rows.values()), rows)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertGreater(db.execute("SELECT count(*) FROM sources WHERE path='app/__init__.py'").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
