"""Atualização das duas pontas de uma ligação, inclusive antes dos testes."""
import json
from pathlib import Path
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import tempfile
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza.__main__ import main
from baliza import hook_runtime, note_sync, integration
from baliza.git_scope import git
from baliza.portable import Project


class Sync(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        self.write("entry.py", "# initial\n")
        self.base=self.commit()
        self.cli("preference","--answer","Sim")
        self.cli("integrate","--auto","--apply")
        self.write("ledger.py", "def book(): return 1\n")
        self.write("entry.py", "from ledger import book\n")
        self.write("tests/test_ledger.py","import ledger\n")

    def commit(self):
        git(self.root,"add","*.py")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","sample")
        return git(self.root,"rev-parse","HEAD").decode().strip()

    def cli(self,*args,code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            status=main(["--root",str(self.root),*args])
        self.assertEqual(status,code,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue())

    def write(self,path,content):
        dest=self.root/path
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(content.encode())

    def read(self,path):
        return (self.root/path).read_bytes().decode()

    def edit(self):
        return hook_runtime.event_result(self.root,self.base,"PostToolUse",
            dict(cwd=str(self.root),session_id="edit",hook_event_name="PostToolUse",tool_name="apply_patch"),portable=True)

    def test_update_reverse_and_remove_last_reference(self):
        self.assertEqual(self.cli("maintain","--changed","--preview")["count"],2)
        self.assertNotIn("baliza:links",self.read("entry.py"))
        self.assertEqual(self.edit(),{})
        self.assertIn("Uses ledger.py",self.read("entry.py"))
        self.assertIn("Used by entry.py",self.read("ledger.py"))
        self.assertIn("Tests tests/test_ledger.py",self.read("ledger.py"))
        self.assertEqual(self.read("tests/test_ledger.py"),"import ledger\n")
        self.assertEqual(self.cli("maintain","--apply")["count"],0)
        self.base=self.commit()
        self.write("other.py","def book(): return 2\n")
        self.write("entry.py",self.read("entry.py").replace("from ledger","from other"))
        self.assertEqual(self.edit(),{})
        self.assertIn("Uses other.py",self.read("entry.py"))
        self.assertNotIn("ledger.py",self.read("entry.py"))
        self.assertNotIn("entry.py",self.read("ledger.py"))
        self.assertIn("Used by entry.py",self.read("other.py"))
        (self.root/"tests/test_ledger.py").unlink()
        self.assertEqual(note_sync.automatic(self.root)["status"],"updated")
        self.assertEqual(self.read("ledger.py"),"def book(): return 1\n")
        self.assertEqual(self.cli("maintain","--remove","--apply")["count"],2)
        self.assertEqual(self.read("entry.py"),"from other import book\n")

    def test_edited_marker_and_disabled_state(self):
        self.cli("maintain","--apply")
        edited=self.read("entry.py").replace("Uses ledger.py","Use manual.py")
        self.write("entry.py",edited)
        result=self.cli("maintain","--apply",code=2)
        self.assertEqual(result["conflicts"],["entry.py"])
        self.assertEqual(self.read("entry.py"),edited)
        self.cli("preference","--answer","Não")
        self.write("new.py","import ledger\n")
        self.assertEqual(note_sync.automatic(self.root),{})
        self.assertEqual(self.read("new.py"),"import ledger\n")

    def test_conflict_and_partial_avoid_adopting_unowned_code(self):
        self.write("extra.py","import ledger\n")
        self.write("unreadable.py","\x00")
        self.assertEqual(note_sync.automatic(self.root)["status"],"partial")
        self.assertEqual(self.read("extra.py"),"import ledger\n")
        (self.root/"unreadable.py").unlink()
        self.write("docs/BALIZA.md","manual\n")
        self.assertEqual(note_sync.automatic(self.root)["status"],"conflict")
        self.assertEqual(self.read("extra.py"),"import ledger\n")

    def test_all_changed_files_recover_together(self):
        original=integration._put
        def fail(root,path,data):
            if path=="ledger.py":
                raise OSError("write failure")
            return original(root,path,data)
        with patch("baliza.integration._put",side_effect=fail):
            self.assertEqual(note_sync.automatic(self.root)["status"],"conflict")
        self.assertEqual(self.read("entry.py"),"from ledger import book\n")

    def test_removal_from_git_baseline_keeps_authored_text_visible(self):
        self.write("handbook.py","# See ledger.py for the booking rules.\n")
        self.commit()
        (self.root/"ledger.py").unlink()
        data=self.cli("maintain","--changed","--keys")
        row=next(r for r in data["stale"] if r["path"]=="handbook.py")
        self.assertEqual(row["missing"],"ledger.py")
        self.assertEqual(self.cli("dismiss","--session","s","--key",row["key"])["status"],"dismissed")
        self.assertEqual(self.read("handbook.py"),"# See ledger.py for the booking rules.\n")

    def test_previous_managed_summary_is_refreshed(self):
        self.write("solo.py","def earlier(): return 1\n")
        self.cli("integrate","--annotate","solo.py","--apply")
        self.write("solo.py",self.read("solo.py").replace("def earlier","def actual"))
        self.assertEqual(note_sync.automatic(self.root)["status"],"updated")
        self.assertIn("define actual.",self.read("solo.py"))
        self.assertNotIn("earlier",self.read("solo.py"))
        self.assertEqual(note_sync.sync(Project(self.root,persist=False),set())["status"],"current")

    def test_intact_navigation_does_not_break_original_undo(self):
        original = self.read("ledger.py")
        self.cli("integrate","--annotate","ledger.py","--apply")
        self.cli("maintain","--file","ledger.py","--apply")
        self.assertIn("baliza:links",self.read("ledger.py"))
        self.assertIn("baliza:doc",self.read("ledger.py"))
        self.cli("integrate","--undo","--apply")
        self.assertEqual(self.read("ledger.py"),original)
