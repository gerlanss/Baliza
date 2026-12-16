"""Manual priorities remain separate from warnings, test status and cached facts."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from baliza import evidence, review, risk
from baliza.__main__ import main
from baliza.portable import Project


def branched(name, count=12):
    cases = "".join(f"    if x == {i}: return {i}\n" for i in range(count))
    return f"def {name}(x):\n{cases}    return None\n"


class Risk(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.write("a.py", branched("first"))
        self.write("z.py", branched("last"))

    def write(self, name, body):
        target = self.root / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(body, encoding="utf-8")

    def rows(self, **kwargs):
        project = Project(self.root, persist=False)
        return risk.rank(project, review.audit(project), **kwargs)

    def test_manual_review_ranks_before_truncation_without_git(self):
        self.write("client.py", "from z import last\nlast(0)\nlast(2)\n")
        self.write("tests/test_a.py", "from a import first\nassert first(0) == 0\n")
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["--root", str(self.root), "review", "--limit", "1", "--json"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["total"], 2)
        row, = data["findings"]
        self.assertEqual(row["name"], "last")
        self.assertEqual(row["evidence"]["consumers"], 1)
        self.assertEqual(row["evidence"]["consumer_example"], "client.py")
        self.assertIsNone(row["evidence"]["history"])
        self.assertIsNone(row["evidence"]["coverage"])
        first = self.rows(focus="a.py", limit=1)[0]
        self.assertEqual(first["name"], "first")
        self.assertEqual(first["evidence"]["focus"], "direct")
        self.assertEqual(first["evidence"]["test_links"], 1)
        self.assertIsNone(first["evidence"]["coverage"])
        self.assertFalse((self.root / ".baliza").exists())

    def test_direct_test_links_are_symbol_scoped_and_do_not_prove_execution(self):
        self.write("a.py", branched("first") + branched("second"))
        self.write("test_a.py", "from a import first\nassert first(2) == 2\n")
        rows = {r["name"]: r for r in self.rows()}
        self.assertGreater(rows["second"]["score"], rows["first"]["score"])
        self.assertEqual(rows["second"]["evidence"]["test_links"], 0)
        self.assertEqual(rows["second"]["evidence"]["file_tests"], 1)
        self.assertIsNone(rows["first"]["evidence"]["coverage"])

    def test_complexity_and_callers_rank_without_changing_hook_inputs(self):
        self.write("z.py", branched("last", 24))
        project = Project(self.root, persist=False)
        rows = review.audit(project)
        original = json.dumps(rows)
        self.assertEqual(risk.rank(project, reversed(rows), limit=1)[0]["path"], "z.py")
        self.assertEqual(json.dumps(review.audit(project)), original)
        with patch("baliza.risk._history", side_effect=AssertionError("unexpected history query")):
            self.assertEqual(list(review.hints(review.audit(project))), [])

    def test_route_consumer_is_not_attributed_to_every_function_in_file(self):
        self.write("z.py", "from fastapi import FastAPI\napp = FastAPI()\n"
                   '@app.get("/orders")\n' + branched("last") + branched("other"))
        self.write("app.js", "export function load() { return fetch('/orders'); }")
        self.write("tests/test_order.js", "fetch('/orders');")
        rows = {r["name"]: r for r in self.rows()}
        self.assertEqual(rows["last"]["evidence"]["consumer_example"], "app.js")
        self.assertEqual(rows["last"]["evidence"]["test_links"], 1)
        self.assertEqual(rows["other"]["evidence"]["consumers"], 0)
        self.assertEqual(rows["other"]["evidence"]["file_consumers"], 1)
        self.assertEqual(rows["other"]["evidence"]["test_links"], 0)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.email=test@example.invalid", "-c", "user.name=Fixture",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "update")

    def test_recent_git_changes_explain_higher_priority_in_single_query(self):
        self.git("init", "--template=", "-q")
        self.git("config", "core.hooksPath", "unused")
        self.commit()
        self.write("z.py", "# updated\n" + branched("last"))
        self.commit()
        # Restoring the whole native environment drops empty Git values on Windows.
        with patch.object(os, "environ", {**os.environ, "GIT_DIR": str(self.root / "not-a-repository")}):
            with patch("subprocess.run", wraps=subprocess.run) as run:
                top, rest = self.rows()
        logs = [c for c in run.call_args_list if "log" in c.args[0]]
        self.assertEqual(len(logs), 1)
        self.assertEqual(top["path"], "z.py")
        self.assertEqual(top["evidence"]["history"]["sample"], 2)
        self.assertEqual(top["evidence"]["history"]["changes"], 2)
        self.assertEqual(rest["evidence"]["history"]["changes"], 1)
        self.assertGreater(top["score"], rest["score"])

    def run_tests(self, payload=None):
        action = "pass" if payload is None else f"Path('coverage.json').write_text({payload!r})"
        self.write("tests/test_fake.py", "import unittest\nfrom pathlib import Path\n"
                   f"class Checks(unittest.TestCase):\n    def test_local(self): {action}\n")
        command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
        result = evidence.run(self.root, command, quiet=True)
        self.assertEqual(result["tests"]["status"], "aprovado")

    def report(self):
        return json.dumps({"files": {
            "z.py": {"executed_lines": [1, 2], "missing_lines": [5, 8]},
            "a.py": {"executed_lines": [1, 2, 3], "missing_lines": []},
            "../elsewhere.py": {"executed_lines": [1], "missing_lines": []},
        }})

    def test_line_report_requires_producer_and_matching_report_and_source_hashes(self):
        self.write("z.py", branched("last") + branched("other"))
        self.run_tests(self.report())
        top, *others = self.rows()
        self.assertEqual(top["name"], "last")
        self.assertEqual(top["evidence"]["coverage"], dict(
            source="coverage.json", executed=2, missing=2, first_missing=5))
        self.assertIsNone(next(r for r in others if r["name"] == "other")["evidence"]["coverage"])
        self.write("coverage.json", self.report() + " ")
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))
        self.write("coverage.json", self.report())
        self.write("z.py", branched("last", 17))
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))

    def test_preexisting_or_ignored_report_does_not_supply_line_coverage(self):
        self.write("coverage.json", self.report())
        self.run_tests()
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))
        (self.root / "coverage.json").unlink()
        self.write(".gitignore", "coverage.json\n")
        self.run_tests(self.report())
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))
        self.assertNotIn("line_coverage_sha256", (self.root / evidence.EVIDENCE).read_text())

    def test_refuse_report_with_conflicting_lines_or_extra_hard_links(self):
        self.run_tests('{"files":{"z.py":{"executed_lines":[1],"missing_lines":[1]}}}')
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))
        self.run_tests(self.report())
        self.assertIsNotNone(self.rows()[0]["evidence"]["coverage"])
        try:
            os.link(self.root / "coverage.json", self.root / "other.json")
        except OSError:
            self.skipTest("hard links unavailable")
        self.assertTrue(all(r["evidence"]["coverage"] is None for r in self.rows()))
