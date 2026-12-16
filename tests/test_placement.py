"""Integração real, startup isolado e deduplicação antes de qualquer teste da aplicação."""
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import placement, hook_runtime, preference
from baliza.__main__ import main
from baliza.git_scope import git
from baliza.portable import Project


class Placement(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.write("app.py","# initial\n")
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        git(self.root,"add","app.py")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","base")
        self.ref=git(self.root,"rev-parse","HEAD").decode().strip()
        env=patch.object(placement,"language",return_value="pt")
        env.start()
        self.addCleanup(env.stop)

    def write(self,name,text):
        p=self.root/name
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_text(text,encoding="utf8")

    def cli(self,*argv):
        with redirect_stdout(StringIO()) as out,redirect_stderr(StringIO()) as err:
            code=main(["--root",str(self.root),*argv])
        self.assertEqual(code,0,err.getvalue())
        return json.loads(out.getvalue())

    def hook(self,kind="SessionStart",source="startup",portable=True):
        event=dict(cwd=str(self.root),hook_event_name=kind,source=source,session_id="test")
        result=hook_runtime.event_result(self.root,self.ref,kind,event,portable=portable)
        return result.get("hookSpecificOutput",{}).get("additionalContext","")

    def integrate(self):
        preference.update(self.root,answer="sim")
        return self.cli("integrate","--auto","--apply")

    def test_before_first_edit(self):
        first=self.integrate()
        self.assertIn("pacote",first["layout"])
        self.assertNotIn("layout",self.cli("integrate","--auto","--apply"))
        for portable in (True,False):
            with patch.object(Project,"__init__",side_effect=AssertionError("startup scanned the tree")):
                hint=self.hook(portable=portable)
            self.assertIn("Antes de escrever",hint)
            self.assertLessEqual(len(hint.encode()),300)
            self.assertNotIn("Antes de escrever",self.hook(source="resume",portable=portable))
        self.assertFalse((self.root/"backend").exists())

    def test_opt_in_with_receipt_only(self):
        preference.update(self.root,answer="sim")
        self.assertNotIn("pacote",self.hook())
        self.integrate()
        self.write("docs/BALIZA.md","# edited by owner")
        self.assertNotIn("pacote",self.hook())
        preference.update(self.root,answer="não")
        self.assertNotIn("pacote",self.hook())

    def test_english_existing_and_contract(self):
        self.write("src/lib.py","# existing")
        with patch.object(placement,"language",return_value="en"):
            self.assertIn("src/",self.integrate()["layout"])
            self.assertIn("src/",self.hook())
            self.assertNotIn("web/",self.hook())
            self.write("architecture.json","{}")
            self.assertIn("architecture.json",placement.guidance(self.root))

    def test_flat_root_once_before_tests(self):
        self.integrate()
        self.write("app.py","import bookings\nimport billing\n")
        self.write("bookings.py","import data_layer\n")
        self.write("billing.py","import data_layer\n")
        self.write("data_layer.py","def read(): return 42\n")
        first=self.hook("PostToolUse")
        self.assertIn("modulos_na_raiz",first)
        self.assertLessEqual(len(first.encode()),300)
        self.write("data_layer.py","def read(): return 43\n")
        self.assertEqual(self.hook("PostToolUse"),"")
        self.assertFalse((self.root/"backend").exists())

    def test_no_noise_for_siblings_or_tests(self):
        for name in ("orders.py","queueing.py","test_orders.py","test_queueing.py","other.py"):
            self.write(name,"# no imports\n")
        self.assertFalse(list(placement.audit(Project(self.root,persist=False))))
        self.write("app.py","import orders\nimport queueing\nimport test_orders\n")
        self.assertFalse(list(placement.audit(Project(self.root,persist=False))))

    def test_extreme_compaction_warns_once_for_editable_styles(self):
        css = "".join(f".panel{i}{{display:block;padding:12px;color:#999}}" for i in range(90))
        self.write("web/site.css",css)
        self.assertNotIn("codigo_compactado",self.hook("PostToolUse"))
        self.integrate()
        hint=self.hook("PostToolUse")
        self.assertIn("codigo_compactado",hint)
        self.assertIn("web/site.css",hint)
        self.write("web/site.css",css+".link{color:red}")
        self.assertNotIn("codigo_compactado",self.hook("PostToolUse"))

    def test_compact_strings_and_generated_sources_are_quiet(self):
        self.integrate()
        css=".panel{display:block;padding:12px;color:#999}"*100
        self.write("sample.js", "const sheet = "+json.dumps(css))
        self.write("compiled.css","/* @generated */\n"+css)
        self.write("external.bundle.css",css)
        self.write("other.css","/*"+css+"*/")
        self.assertNotIn("codigo_compactado",self.hook("PostToolUse"))
