"""The server package requires a flat web application and a verifiable test suite."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

from baliza import folders
from baliza.__main__ import main
from baliza.git_scope import git
from baliza.portable import Project


MODULES = {"pricing.py", "supply.py", "records.py", "access.py"}
MOVES = {p: "backend/" + p for p in MODULES}
FILES = {
    "gateway.py": "from http.server import HTTPServer\nimport pricing, supply, records, access\n"
                  "def summary(): return pricing.total() + supply.count() if access.ready else 0\n"
                  "if __name__ == '__main__': print(summary())\n",
    "pricing.py": "import records\ndef total(): return records.amount * 2\n",
    "supply.py": "from records import amount\ndef count(): return amount\n",
    "records.py": "amount = 7\n",
    "access.py": "ready = True\n",
    "web/index.html": '<script src="view.js"></script>',
    "web/view.js": "document.title = 'Summary';\n",
    "tests/test_summary.py": "import unittest\nimport gateway\n"
                             "class Summary(unittest.TestCase):\n"
                             "    def test_summary(self): self.assertEqual(gateway.summary(), 21)\n",
}


class PackageLayout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def put(self, path, value):
        file = self.root/path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(value.encode())

    def cli(self, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = main(["--root", str(self.root), *args])
        self.assertEqual(code, 0, (out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue())

    def plans(self, overrides=None, *, changed=None, skipped=()):
        files = {p: text for p, text in (FILES | (overrides or {})).items() if text is not None}
        project = Project(self.root, snapshot=(files, list(skipped)))
        return list(folders.proposals(project, {"tests/test_summary.py"}, changed))

    def integrated(self):
        git(self.root, "init", "-q", "--template=")
        self.put("gateway.py", "# initial\n")
        self.cli("preference", "--answer", "Sim")
        self.cli("integrate", "--auto", "--apply")
        for path, text in FILES.items():
            self.put(path, text)

    def test_automatic_after_verified_suite_and_only_once(self):
        self.integrated()
        args = ("--portable", "test", "--run", "--", sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests")
        result = self.cli(*args)
        report = result.get("organization", {})
        self.assertEqual(report.get("status"), "applied", result)
        self.assertEqual(report["moves"], MOVES)
        self.assertEqual(report["tests"]["count"], 1)
        self.assertTrue((self.root/"backend/__init__.py").is_file())
        self.assertIn("import backend.pricing as pricing", (self.root/"gateway.py").read_text("utf8"))
        self.assertIn("from backend.records import amount", (self.root/"backend/supply.py").read_text("utf8"))
        self.assertFalse(any((self.root/p).exists() for p in MODULES))
        self.assertEqual((self.root/"web/view.js").read_text("utf8"), FILES["web/view.js"])
        self.assertNotIn("organization", self.cli(*args))

    def test_git_changed_requires_proposed_source(self):
        self.integrated()
        git(self.root, "-c", "core.autocrlf=false", "add", "--", *FILES)
        git(self.root, "-c", "core.hooksPath=unused", "-c", "user.name=Test",
            "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        self.put("web/view.js", "document.title = 'New';\n")
        self.assertEqual(self.cli("organize", "--changed")["status"], "unchanged")
        self.put("records.py", "amount = 8\n")
        self.assertEqual(self.cli("organize", "--changed")["moves"], MOVES)

    def test_requires_unique_entry_reachability_and_cohesion_without_entry(self):
        self.assertEqual(self.plans(), [MOVES])
        for changes in (
                {"alternative.py": "import pricing"},
                {"supply.py": "def count(): return 1"},
                {"pricing.py": "import gateway, records"},
                {"gateway.py": "import pricing, access", "supply.py": "import records, side",
                 "side.py": "import supply", "tests/test_summary.py": "import pricing, records, supply, access, side"},
                {"other.py": "import access", "gateway.py": "import pricing, supply, records, access, other"}):
            with self.subTest(changes=changes):
                self.assertFalse(self.plans(changes))

    def test_test_import_may_have_only_one_intermediate(self):
        indirect = {"gateway.py": "import pricing, supply, access"}
        self.assertFalse(self.plans(indirect))
        indirect["tests/test_summary.py"] = "import gateway, records"
        self.assertEqual(self.plans(indirect), [MOVES])
        self.assertFalse(self.plans({"tests/test_summary.py": "import pricing, records, supply"}))

    def test_no_ambiguous_partial_or_existing_layout(self):
        self.assertFalse(self.plans(skipped=["extra.py"]))
        self.assertEqual(self.plans({".tools/check.py": "import sys"}), [MOVES])
        for changes in ({"web/index.html": None}, {"web/view.js": None}, {"view.js": "x()"},
                        {".tools/check.py": "import records"},
                        {"admin/index.html": ""}, {"lib/helper.py": ""}, {"pkg/__init__.py": ""},
                        {"architecture.json": "{}"}, {"access.py": "# @generated\nready=True"},
                        {"main.go": "package main"}):
            with self.subTest(changes=changes):
                self.assertFalse(self.plans(changes))
        self.put("BACKEND.txt", "reserved")
        self.assertFalse(self.plans())
        (self.root/"BACKEND.txt").unlink()
        self.put("backend/manual.txt", "keep")
        self.assertFalse(self.plans())

    def test_prior_responsibility_with_strong_subgroup_stays_first(self):
        plans = self.plans({
            "gateway.py": "import orders_total, orders_tax_rate, orders_tax_base, access",
            "records.py": None, "pricing.py": None, "supply.py": None,
            "orders_total.py": "import orders_tax_rate", "orders_tax_rate.py": "import orders_tax_base",
            "orders_tax_base.py": "base = 10",
        })
        self.assertEqual(plans[0], {"orders_total.py": "orders/orders_total.py",
                                    "orders_tax_rate.py": "orders/tax/orders_tax_rate.py",
                                    "orders_tax_base.py": "orders/tax/orders_tax_base.py"})
