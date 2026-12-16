"""Decision history is opt-in, source-linked and separate from prompts and map updates."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from isolated_profile import isolate_preferences
from baliza.__main__ import main


class Decisions(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root / "ledger.py"
        self.path.write_text("def save(): pass\n", encoding="utf8")
        self.args = ("decision", "--title", "Fila ordenada", "--why", "A gravação precisa preceder o envio.",
                     "--file", "ledger.py")

    def call(self, *args, expected=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            status = main(["--root", str(self.root), *args])
        self.assertEqual(status, expected, err.getvalue())
        return json.loads((err if expected else out).getvalue())

    def integrate(self):
        self.call("preference", "--answer", "Yes", "--apply")

    def test_preview_and_denial_leave_no_documents(self):
        self.assertEqual(self.call(*self.args)["status"], "planned")
        self.call(*self.args, "--apply", expected=2)
        self.call("preference", "--answer", "No", "--apply")
        self.call(*self.args, "--apply", expected=2)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_decisions_recalled_in_plans_impact_and_maintenance(self):
        self.integrate()
        row = self.call(*self.args, "--apply")
        self.assertEqual(row["status"], "recorded")
        self.assertEqual(self.call(*self.args, "--apply")["status"], "current")
        doc = (self.root/row["path"]).read_text(encoding="utf8")
        self.assertIn("A gravação precisa preceder o envio.", doc)
        self.assertNotIn(self.path.read_text(), doc)
        for cmd in (("decision", "--file", "ledger.py"), ("--portable", "impact", "ledger.py", "--json"),
                    ("plan", "ordenada", "--json"), ("maintain", "--file", "ledger.py")):
            self.assertEqual(self.call(*cmd)["decisions"][0]["id"], row["id"])
        self.path.write_text("def save(): return 1\n", encoding="utf8")
        item = self.call("decision")["decisions"][0]
        self.assertEqual(item["status"], "review")
        self.assertEqual(item["changed"], ["ledger.py"])

    def test_explicit_supersession_preserves_history_and_original_bytes(self):
        self.integrate()
        old = self.call(*self.args, "--apply")
        original = (self.root/old["path"]).read_bytes()
        args = ("decision", "--title", "Batch", "--why", "The queue commits each batch.",
                "--file", "ledger.py", "--supersedes", old["id"], "--apply")
        row = self.call(*args)
        self.assertEqual(self.call(*args)["status"], "current")
        self.assertEqual(self.call("decision")["decisions"][0]["id"], row["id"])
        self.assertEqual(self.call("decision", "--history")["total"], 2)
        self.assertEqual((self.root/old["path"]).read_bytes(), original)
        self.assertEqual(self.call("plan", "ordenada", "--json")["status"], "no_match")
        self.call(*self.args, "--supersedes", "not-an-id", "--apply", expected=2)

    def test_existing_or_edited_file_is_never_overwritten(self):
        self.integrate()
        row = self.call(*self.args, "--apply")
        path = self.root/row["path"]
        path.write_text("manual text", encoding="utf8")
        self.call(*self.args, "--apply", expected=2)
        data = self.call("decision")
        self.assertTrue(data["partial"])
        self.assertEqual(data["total"], 0)
        self.assertEqual(path.read_bytes(), b"manual text")

    def test_ignored_replacement_source_never_restores_retired_rationale(self):
        from baliza.decisions import records
        from baliza.portable import Project
        self.integrate()
        old = self.call(*self.args, "--apply")
        (self.root/"new.py").write_text("x=1")
        self.call("decision", "--title", "Batch", "--why", "New queue",
                  "--file", "new.py", "--supersedes", old["id"], "--apply")
        snapshot = Project(self.root, persist=False)
        (self.root/".gitignore").write_text("new.py\n")
        self.assertEqual(self.call("decision")["total"], 0)
        rows, partial = records(snapshot)
        self.assertTrue(partial)
        self.assertEqual([row["status"] for row in rows], ["superseded"])

    def test_ignored_source_or_record_is_never_recalled(self):
        self.integrate()
        self.call(*self.args, "--apply")
        (self.root/"other.py").write_text("x=1\n")
        for pattern in ("ledger.py", "docs/decisions/"):
            (self.root/".gitignore").write_text(pattern+"\n")
            self.assertEqual(self.call("decision")["total"], 0)
            self.assertNotIn("ordenada", str(self.call("plan", "ordenada", "--json")))
            self.call(*self.args, "--apply", expected=2)

    def test_noncanonical_paths_and_multiline_reasons_are_refused(self):
        self.integrate()
        for field, value in (("--file", "../user.py"), ("--file", "ledger.py:stream"),
                             ("--why", "One\nTwo"), ("--title", "<script>")):
            self.call(*self.args, field, value, "--apply", expected=2)
        self.assertFalse((self.root/"docs/decisions").exists())
