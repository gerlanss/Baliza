"""The manifest index applies project exclusions before reading source files."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from baliza.index import DATABASE, collect, local_cache
from baliza.manifest import load
from baliza.rules import check


class ManifestIgnore(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.put("store/__init__.py", "def run(): pass\n")
        self.put("store/private/secret.py", "def confidential_operation(): pass\n")
        self.put("store/private/ok.py", "def public_operation(): pass\n")
        self.put("suite/test_store.py", "def test_run(): pass\n")
        self.put("architecture.json", json.dumps(dict(schema=1, modules=[dict(
            name="store", root="store", entry="store/__init__.py", public=["run"],
            tests=["suite"], responsibility="Estoque.")])) )
        self.manifest = load(self.root)

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf8")
        return path

    def test_nested_ignore_and_negation_filter_before_source_read_without_git(self):
        self.put(".gitignore", "store/private/*\n!store/private/ok.py\n")
        original = Path.read_bytes
        def read(path):
            if path == self.root / "store/private/secret.py":
                raise AssertionError("ignored source was read")
            return original(path)
        with patch.object(Path, "read_bytes", read):
            records = collect(self.manifest)
        self.assertNotIn("store/private/secret.py", records)
        self.assertIn("store/private/ok.py", records)
        self.assertIn("store/__init__.py", records)
        self.assertIn("suite/test_store.py", records)

    def test_new_ignore_prunes_index_records_for_previously_indexed_file(self):
        collect(self.manifest, persist=True)
        with closing(sqlite3.connect(self.root / DATABASE)) as db:
            self.assertEqual(db.execute(
                "SELECT count(*) FROM files WHERE path=?",
                ("store/private/secret.py",)).fetchone()[0], 1)
        self.put(".gitignore", "store/private/\n")
        records = collect(self.manifest, persist=True)
        self.assertNotIn("store/private/secret.py", records)
        with closing(sqlite3.connect(self.root / DATABASE)) as db:
            for table in ("files", "brief", "links"):
                self.assertEqual(db.execute(
                    f"SELECT count(*) FROM {table} WHERE path LIKE ?",
                    ("store/private/%",)).fetchone()[0], 0)

    def test_explicitly_tracked_file_is_also_excluded(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.root), "add", "store/private/secret.py"],
                       check=True, capture_output=True)
        self.put(".gitignore", "store/private/\n")
        self.assertNotIn("store/private/secret.py", collect(self.manifest))

    def test_check_reports_partial_and_does_not_read_ignored_even_if_changed(self):
        self.put(".gitignore", "store/private/\n")
        forbidden = self.root / "store/private/secret.py"
        read_text, read_bytes = Path.read_text, Path.read_bytes
        def guarded_text(path, *args, **kwargs):
            if path == forbidden:
                raise AssertionError("ignored source was read")
            return read_text(path, *args, **kwargs)
        def guarded_bytes(path):
            if path == forbidden:
                raise AssertionError("ignored source was read")
            return read_bytes(path)
        with patch.object(Path, "read_text", guarded_text), patch.object(Path, "read_bytes", guarded_bytes):
            results = check(self.manifest, {"store/private/secret.py"}, None)
            self.assertIn("analise_parcial", [row["rule"] for row in results])
            with local_cache(self.manifest) as cache:
                records = collect(self.manifest, cache=cache)
                results = check(self.manifest, {"store/private/secret.py"}, None,
                                cache=cache, context=records)
                self.assertIn("analise_parcial", [row["rule"] for row in results])

    def test_ignored_source_outside_manifest_does_not_mark_analysis_partial(self):
        self.put(".gitignore", "scratch/\n")
        self.put("scratch/note.py", "ignored = True\n")
        results = check(self.manifest, {"scratch/note.py"}, None)
        self.assertNotIn("analise_parcial", [row["rule"] for row in results])


if __name__ == "__main__":
    unittest.main()
