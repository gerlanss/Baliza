"""Managed cache cleanup uses disposable projects and never touches user projects."""
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import preference
from baliza.__main__ import main
from baliza.index import DATABASE, local_cache, collect, purge_ignored
from baliza.manifest import load
from baliza.portable import Project


class CachePrivacy(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "app.js").write_text("export function publicThing() {}\n", encoding="utf8")
        private = self.root / "private"
        private.mkdir()
        (private / "secret.js").write_text("export function secretThing() {}\n", encoding="utf8")
        preference.update(self.root, answer="sim")
        self.call("integrate", "--apply")
        Project(self.root, persist=True)
        self.db = self.root / DATABASE
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE base_sources(path TEXT PRIMARY KEY,digest TEXT,facts TEXT,checksum TEXT)")
            for table in ("files", "base_sources"):
                db.execute(f"INSERT INTO {table} VALUES (?,?,?,?)", ("private/secret.js", "d", "{}", "c"))
            db.execute("INSERT INTO brief VALUES (?,?,?)", ("private/secret.js", "{}", "c"))
            db.execute("INSERT INTO links VALUES (?,?,?,?)", ("private/secret.js", 1, "defines", "private.secret"))
            db.execute("CREATE TABLE seen_context(query TEXT PRIMARY KEY,expires INTEGER NOT NULL,hashes TEXT NOT NULL)")
            db.execute("INSERT INTO seen_context VALUES (?,?,?)", ("unrelated", 42, "[]"))

    def call(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main(["--root", str(self.root), *args])
        self.assertEqual(result, expected, err.getvalue())
        return json.loads(out.getvalue())

    def mark_ignored(self):
        (self.root / ".gitignore").write_text("private/\n", encoding="utf8")

    def counts(self):
        with closing(sqlite3.connect(self.db)) as db:
            return {name: db.execute(f"SELECT count(*) FROM {name} WHERE path LIKE 'private/%'").fetchone()[0]
                    for name in ("sources", "base_sources", "files", "brief", "links")}

    def test_sync_apply_cleans_all_five_tables_and_preserves_memory(self):
        self.assertTrue(all(self.counts().values()))
        self.mark_ignored()
        self.assertEqual(self.call("sync", "--apply")["cache_cleanup"], "clean")
        self.assertFalse(any(self.counts().values()))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT hashes FROM seen_context WHERE query='unrelated'").fetchone(), ("[]",))
            self.assertEqual(db.execute("SELECT count(*) FROM sources WHERE path='app.js'").fetchone(), (1,))

    def test_sync_purges_even_if_map_was_edited(self):
        self.mark_ignored()
        (self.root / "docs/BALIZA.md").write_text("Manual map\n", encoding="utf8")
        result = self.call("sync", "--apply", expected=2)
        self.assertEqual(result, {"status": "conflict", "cache_cleanup": "clean"})
        self.assertFalse(any(self.counts().values()))

    def test_preview_and_refusal_do_not_modify_index(self):
        self.mark_ignored()
        before = self.db.read_bytes()
        self.call("sync")
        self.assertEqual(self.db.read_bytes(), before)
        preference.update(self.root, answer="não")
        self.call("sync", "--apply", expected=2)
        self.assertEqual(self.db.read_bytes(), before)

    def test_absent_index_is_not_created(self):
        self.db.unlink()
        self.mark_ignored()
        self.assertEqual(self.call("sync", "--apply")["cache_cleanup"], "absent")
        self.assertFalse(self.db.exists())

    def test_sync_cleans_cache_when_all_sources_become_ignored(self):
        (self.root / ".gitignore").write_text("*.js\n", encoding="utf8")
        result = self.call("sync", "--apply")
        self.assertEqual(result["cache_cleanup"], "clean")
        with closing(sqlite3.connect(self.db)) as db:
            for name in ("sources", "base_sources", "files", "brief", "links"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {name}").fetchone(), (0,))

    def test_stop_cleans_cache_when_all_sources_become_ignored(self):
        from baliza.hook_runtime import refresh_map
        (self.root / ".gitignore").write_text("*.js\n", encoding="utf8")
        self.assertIn(refresh_map(self.root, 0), {"updated", "current"})
        self.assertFalse(any(self.counts().values()))

    def test_unknown_table_or_trigger_is_preserved_and_reported(self):
        for sql in ("CREATE TABLE foreign_data(x)",
                    "CREATE TRIGGER forbidden AFTER DELETE ON sources BEGIN DELETE FROM files; END"):
            with self.subTest(sql=sql), closing(sqlite3.connect(self.db)) as db, db:
                db.execute(sql)
                self.mark_ignored()
                before = self.db.read_bytes()
                result = self.call("sync", "--apply", expected=2)
                self.assertEqual(result, {"status": "cache_unavailable", "cache_cleanup": "unavailable"})
                self.assertEqual(self.db.read_bytes(), before)
                if "TRIGGER" in sql:
                    db.execute("DROP TRIGGER forbidden")
                else:
                    db.execute("DROP TABLE foreign_data")

    def test_invalid_cached_path_and_locked_cache_are_not_touched(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO sources VALUES (?,?,?,?)", ("../private/escape.js", "d", "{}", "c"))
        self.mark_ignored()
        self.assertEqual(self.call("sync", "--apply", expected=2)["status"], "cache_unavailable")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM sources WHERE path='../private/escape.js'")
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("BEGIN EXCLUSIVE")
            self.assertEqual(self.call("sync", "--apply", expected=2)["status"], "cache_unavailable")
            db.rollback()

    def test_changed_rules_abort_cleanup_transaction(self):
        self.mark_ignored()
        project = Project(self.root, persist=False)
        with patch("baliza.ignore.ignore_paths", side_effect=[{"private/secret.js"}, set()]):
            self.assertEqual(purge_ignored(project.man), "unavailable")
        self.assertTrue(all(self.counts().values()))

    def test_stale_portable_writer_does_not_reinsert_ignored_file(self):
        self.mark_ignored()
        # The inventory and first check see the old state; the writer sees the new rule.
        with patch("baliza.portable.ignore_paths", side_effect=[set(), set(), {"private/secret.js"}]):
            with self.assertRaisesRegex(ValueError, "exclusion rules changed"):
                Project(self.root, persist=True)
        self.assertEqual(self.counts()["sources"], 0)

    def test_stale_manifest_writer_does_not_reinsert_ignored_file(self):
        root = self.root / "python"
        root.mkdir()
        (root / "store").mkdir()
        (root / "store/__init__.py").write_text("def run(): return 1\n", encoding="utf8")
        (root / "store/private.py").write_text("def hidden(): pass\n", encoding="utf8")
        (root / "tests").mkdir()
        (root / "tests/test_store.py").write_text("def test_run(): pass\n", encoding="utf8")
        (root / "architecture.json").write_text(json.dumps(dict(schema=1, modules=[dict(
            name="store", root="store", entry="store/__init__.py", public=["run"],
            tests=["tests"], responsibility="Store.") ])), encoding="utf8")
        manifest = load(root)
        with self.assertRaisesRegex(ValueError, "exclusion rules changed"):
            with local_cache(manifest) as cache:
                collect(manifest, cache=cache)
                (root / ".gitignore").write_text("store/private.py\n", encoding="utf8")
        with closing(sqlite3.connect(root / DATABASE)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM files WHERE path='store/private.py'").fetchone(), (0,))
