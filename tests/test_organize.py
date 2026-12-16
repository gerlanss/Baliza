"""End-to-end organization test in a disposable integration."""
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza.__main__ import main
from baliza import evidence, organize
from baliza.portable import Project
from baliza.git_scope import git


NAMES = ["sales_order","sales_refund_action","sales_refund_card_rate",
         "sales_refund_card_dispute_open","sales_refund_card_dispute_close"]
CMD = [sys.executable,"-B","-m","unittest","discover","-s","tests"]


class Organize(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        git(self.root,"init","-q","--template=")
        self.write("entry.py","# initial\n")
        self.cli("preference","--answer","Sim")
        self.cli("integrate","--auto","--apply")

    def cli(self,*args,code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            status = main(["--root",str(self.root),*args])
        self.assertEqual(status,code,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue())

    def write(self,name,data):
        path = self.root/name
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(data.encode())

    def fixture(self, assertion=""):
        for i,name in enumerate(NAMES):
            body = f"import {NAMES[i+1]}\r\n" if i+1<len(NAMES) else ""
            self.write(name+".py",body+"amount = 42\r\n")
        self.write("entry.py","# See sales_order.py for the amount.\nfrom sales_order import amount\n")
        self.write("tests/test_sales.py","import unittest\n"+"".join(f"import {m}\n" for m in NAMES)+
                   "class TestSales(unittest.TestCase):\n    def test_sales(self):\n"
                   "        self.assertEqual(sales_order.amount,42)\n"+assertion)

    def snapshot(self):
        return {p.relative_to(self.root):p.read_bytes() for p in self.root.rglob("*")
                if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts}

    def test_organization_preserves_paths_required_by_a_decision(self):
        self.fixture()
        self.cli("decision","--file","sales_order.py","--title","Keep the entry public",
                 "--why","Other applications import this file directly.","--apply")
        before = self.snapshot()
        self.assertEqual(self.cli("organize","--apply")["status"],"unchanged")
        self.assertEqual(before, self.snapshot())

    def test_organization_preserves_a_script_target(self):
        self.fixture()
        self.write("launch.js", "import {spawn} from 'node:child_process';\nspawn('python',['sales_order.py']);\n")
        before = self.snapshot()
        self.assertEqual(self.cli("organize","--apply")["status"],"unchanged")
        self.assertEqual(before, self.snapshot())

    def test_organization_preserves_an_implementation_path(self):
        self.fixture()
        self.write("sales_order.py", "import sales_refund_action\namount = 42\ndef total(): return amount\n")
        self.write("sales.sema", "module sales {\n task checkout {\n  python: sales_order.total\n }\n}\n")
        before = self.snapshot()
        self.assertEqual(self.cli("organize","--apply")["status"],"unchanged")
        self.assertEqual(before, self.snapshot())

    def test_nested(self):
        self.fixture()
        before = self.snapshot()
        plan = self.cli("organize")
        self.assertEqual(plan["status"],"planned",plan)
        self.assertEqual(before,self.snapshot())
        dest = "sales/refund/card/dispute/"+NAMES[-1]+".py"
        self.assertEqual(plan["moves"][NAMES[-1]+".py"],dest)
        result = self.cli("organize","--apply")
        self.assertEqual(result["status"],"applied",result)
        self.assertEqual(result["tests"]["count"],1)
        self.assertIn(b"\r\n",(self.root/dest).read_bytes())
        self.assertTrue((self.root/dest).with_name("__init__.py").is_file())
        self.assertIn("See sales/sales_order.py",(self.root/"entry.py").read_text())
        self.assertIn("sales_order.py",(self.root/"docs/BALIZA.md").read_text(encoding="utf-8"))
        self.assertFalse((self.root/"sales_order.py").exists())
        self.assertEqual(self.cli("organize","--apply")["status"],"unchanged")

    def test_automatic_verified_only(self):
        self.cli("integrate", "--apply", "--language", "en")
        self.fixture()
        args = ["--portable","test","--run","--",*CMD]
        result = self.cli(*args)
        self.assertEqual(result.get("organization",{}).get("status"),"applied",result)
        self.assertIn("sales/sales_order.py",(self.root/"entry.py").read_text())
        self.assertIn("baliza:links[",(self.root/"sales/sales_order.py").read_text())
        self.assertIn("# Project map", (self.root / "docs/BALIZA.md").read_text(encoding="utf8"))
        with patch("baliza.map_sync.generate", side_effect=AssertionError("stale map after organization")):
            self.assertEqual(organize.map_sync.automatic(self.root), "current")
        self.assertEqual(evidence.status(Project(self.root,persist=False))["status"],"aprovado")
        self.assertNotIn("organization",self.cli(*args))

    def test_rollback(self):
        self.fixture("        self.assertEqual(sales_order.__name__,'sales_order')\n")
        before = self.snapshot()
        result = self.cli("organize","--apply",code=2)
        self.assertEqual(result["status"],"rolled_back")
        self.assertEqual(before,self.snapshot())
        self.assertFalse((self.root/"sales").exists())

    def test_rollback_keeps_concurrent_edits(self):
        self.fixture()
        actual = organize._verify
        def interfere(root, checks, timeout=120):
            proof = actual(root,checks,timeout)
            if (root/"sales").exists():
                self.write("entry.py","# local edit\n")
            return proof
        with patch.object(organize,"_verify",interfere):
            result = self.cli("organize","--apply",code=2)
        self.assertEqual(result["status"],"conflict")
        self.assertEqual((self.root/"entry.py").read_text(),"# local edit\n")
        self.assertTrue((self.root/"sales_order.py").is_file())

    def test_rollback_when_discovery_shrinks(self):
        self.fixture()
        source = (self.root/"tests/test_sales.py").read_text()
        self.write("tests/test_sales.py",source+"    if sales_order.__name__=='sales_order':\n"
                   "        def test_extra(self): self.assertTrue(True)\n")
        before = self.snapshot()
        cmd = [arg for arg in CMD if arg!="-B"]
        result = self.cli("organize","--apply","--verify",*cmd,code=2)
        self.assertEqual(result["status"],"rolled_back")
        self.assertEqual(before,self.snapshot())
        self.assertFalse((self.root/"sales").exists())

    def test_occupied(self):
        self.fixture()
        self.write("sales/private.txt","keep\n")
        self.assertEqual(self.cli("organize")["status"],"unchanged")

    def test_unauthorized(self):
        self.fixture()
        self.cli("preference","--answer","Não")
        self.assertNotIn("organization",self.cli("--portable","test","--run","--",*CMD))
        self.assertFalse((self.root/"sales").exists())

    def test_disjoint_and_uncovered(self):
        self.fixture()
        self.write("sales_order.py","amount=42\n")
        self.assertEqual(self.cli("organize")["status"],"unchanged")
        self.fixture()
        self.write("tests/test_sales.py","import unittest\nimport sales_order\n")
        self.assertEqual(self.cli("organize")["status"],"unchanged")

    @unittest.skipUnless(shutil.which("node"),"Node unavailable")
    def test_node(self):
        self.write("invoice-cost.cjs","exports.amount = 42;\n")
        self.write("invoice-total.cjs","module.exports = require('./invoice-cost.cjs');\n")
        self.write("tests/invoice.test.cjs","const test = require('node:test');\n"
                   "const assert = require('node:assert/strict');\n"
                   "const cost = require('../invoice-total.cjs');\n"
                   "test('amount', () => assert.equal(cost.amount, 42));\n")
        cmd = ["node","--test","tests/invoice.test.cjs"]
        result = self.cli("--portable","test","--run","--",*cmd)
        self.assertEqual(result.get("organization",{}).get("status"),"applied",result)
        self.assertTrue((self.root/"invoice/invoice-cost.cjs").is_file())
