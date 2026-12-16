"""The default API is a JSON protocol for the agent without interactive prompts."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza.integration import MAP, RECEIPT, _render
from baliza.portable import Project


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cli("preference", "--answer", "Sim")

    def put(self, path, content):
        file = self.root/path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(content.encode("utf8"))

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def cli(self, *args, code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            result = main(["--root", str(self.root), *args])
        self.assertEqual(result, code, err.getvalue())
        return json.loads((err if code else out).getvalue())

    def project(self):
        self.put("src/util.ts", "export function add(n: number) {\n  return n + 2;\n}\n")
        for name in ["sale", "cart", "sum"]:
            self.put(f"src/{name}.ts", 'import {add} from "./util";\nadd(2);\n')
        self.put("src/app/items/[id]/page.tsx", "export default function View(){ return null; }\n")
        self.put("package.json", '{"scripts":{"test":"exit 1"},"dependencies":{"next":"15"}}')
        self.put(".env", "FAKE_SECRET=nonpublic")
        self.put("node_modules/no.ts", "export function ignored() {}")

    def test_text_preview_uses_english_labels(self):
        report = dict(action="integrate", applied=False, files=1, skipped=[],
                      limits=[], changes=[dict(action="create", path="new.py",
                      lines_before=0, lines_after=3)], local_files=[], verification="not_run")
        text = _render(report)
        self.assertIn("Integration · preview", text)
        self.assertIn("Create new.py", text)
        self.assertIn("3 lines", text)
        self.assertIn("Review with --diff", text)

    def test_agent_can_follow_next_without_io_during_preview(self):
        self.project()
        original = self.files()
        with patch("subprocess.run", side_effect=AssertionError("execução não autorizada")):
            plan = self.cli("integrate", "--auto")
            self.assertEqual(plan["checks"], [])
            self.assertEqual(self.files(), original)
            self.assertFalse((self.root/RECEIPT).exists())
            result = self.cli(*plan["next"])
            self.assertEqual(result["status"], "applied")
            self.assertEqual(result["verification"], "not_run")
            self.assertIn("baliza:doc", (self.root/"src/util.ts").read_text(encoding="utf8"))
            doc = (self.root/MAP).read_text(encoding="utf8")
            self.assertIn("/items/{id}", doc)
            self.assertIn("src/util.ts", doc)
            self.assertNotIn("nonpublic", doc)
            self.assertNotIn("ignored", doc)
            saved = self.files()
            self.assertEqual(self.cli("integrar", "--auto", "--apply"),
                             {"status": "unchanged", "verification": "not_run"})
            self.assertEqual(self.files(), saved)
            self.cli(*self.cli("integrate", "--undo")["next"])
            self.assertEqual(self.files(), original)

    def test_stamp_binds_unedited_inputs_too(self):
        self.project()
        plan = self.cli("integrate", "--auto")
        self.put("src/cart.ts", "export const item = 2;\n")
        before = self.files()
        failure = self.cli(*plan["next"], code=2)
        self.assertEqual(failure["status"], "stale_plan")
        self.assertIn("stale", failure["error"])
        self.assertEqual(before, self.files())

    def test_pressure_organizes_and_verifies_python_without_a_user_command(self):
        self.put("prices.py", "# regras\n"*998 + "def net(amount):\n    value = amount - 2\n    return value\n")
        self.put("tests/test_price.py",
                 "import unittest\nfrom prices import net\n"
                 "class TestPrice(unittest.TestCase):\n    def test_cost(self): self.assertEqual(net(5), 3)\n")
        original = self.files()
        plan = self.cli("integrate", "--auto")
        self.assertEqual(plan["checks"][0]["kind"], "tests")
        self.assertEqual(plan["extractions"], [["prices.py","net","net.py"]])
        self.assertEqual(plan["limits"][0]["lines"], 999)
        applied = self.cli(*plan["next"])
        self.assertEqual(applied["verification"], "passed")
        self.assertNotIn("next", applied)
        self.assertIn(b"from net import net as net", self.files()["prices.py"])
        self.assertIn("net.py", self.files())
        self.cli("integrate","--undo","--auto","--apply")
        self.assertEqual(self.files(), original)

    def test_failed_automatic_suite_restores_the_entire_batch(self):
        self.put("prices.py", "# regras\n"*998 + "def net(amount):\n    value = amount - 2\n    return value\n")
        self.put("tests/test_price.py", "import unittest\nclass TestBad(unittest.TestCase):\n"
                 "    def test_cost(self): self.fail('caso regressivo')\n")
        original = self.files()
        result = self.cli("integrate","--auto","--apply",code=2)
        self.assertEqual((result["status"],result["verification"]), ("rolled_back","failed"))
        self.assertIn("rolled back", result["error"])
        self.assertIn("caso regressivo", result["error"])
        self.assertEqual(self.files(), original)

    def test_tests_that_change_other_sources_cannot_claim_passed(self):
        self.put("prices.py", "def net(n): return n - 2\n")
        self.put("tests/test_price.py", "import unittest\nfrom pathlib import Path\n"
                 "class TestChangingInput(unittest.TestCase):\n"
                 "    def test_cost(self): Path('extra.py').write_bytes(b'x=1')\n")
        result = self.cli("integrate","--auto","--apply",code=2)
        self.assertEqual(result["status"], "rolled_back")
        self.assertIn("changed", result["error"])
        self.assertNotIn(MAP, self.files())
        self.assertIn("extra.py", self.files())

    def test_unrelated_tests_cannot_trigger_automatic_extraction(self):
        self.put("src/utils.ts", "// regras\n"*999 + "export function net(n: number) {\n  return n - 2;\n}\n")
        self.put("tests/test_price.py", "import unittest\n")
        plan = self.cli("integrate","--auto")
        self.assertNotIn("extractions",plan)
        self.assertEqual(plan["limits"][0]["level"], "error")

    def test_imports_still_link_to_moved_function_not_unrelated_symbols(self):
        self.project()
        self.put("src/fake.ts", 'import {add} from "./util";\n// export { add };\n')
        self.put("src/client.ts", 'import {add} from "./fake";\nadd(1);\n')
        src, dst = "src/util.ts", "src/calculate.ts"
        plan = self.cli("integrate", "--extract", src, "add", dst, "--annotate", dst,
                        "--diff", "--json", "--apply")
        self.assertNotIn(RECEIPT, [item["path"] for item in plan["changes"]])
        self.assertTrue(all(item["diff"] for item in plan["changes"]))
        project = Project(self.root, persist=False)
        paths = {i["path"] for i in project.query(dst,"add")["consumers"]}
        self.assertEqual(paths, {"src/sale.ts","src/cart.ts","src/sum.ts"})
        self.assertEqual(self.cli("integrate", "--json")["changes"], [])

    def test_do_not_replace_human_map_or_worsen_debt(self):
        self.project()
        self.put(MAP, "# Documentação da equipe")
        original = self.files()
        self.cli("integrate","--auto","--apply",code=2)
        self.assertEqual(original, self.files())
        self.put("almost.py", "# line\n"*999+"def valid(): return 2\n")
        err = self.cli("integrate","--annotate","almost.py","--apply",code=2)
        self.assertIn("excess",err["error"])

    def test_full_audit_and_short_default_response(self):
        for i in range(8):
            self.put(f"large{i}.go","// x\n"*1001)
        info = self.cli("integrate")
        self.assertEqual(info["total_limits"], 8)
        self.assertEqual(len(info["limits"]), 3)
        self.assertEqual(len(self.cli("integrate","--json")["limits"]), 8)
