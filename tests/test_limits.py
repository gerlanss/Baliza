"""Limites portáteis, inclusive a separação entre auditoria e gancho."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from baliza.__main__ import main
from baliza.git_scope import git
from baliza.hook_runtime import event_result
from baliza.limits import audit
from baliza.portable import Project


class Limits(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, path, text):
        target = self.root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    def commit(self):
        git(self.root, "init", "-q", "--template=")
        git(self.root, "-c", "core.autocrlf=false", "add", ".")
        git(self.root, "-c", "core.hooksPath=unused", "-c", "user.name=Test",
            "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "base")

    def cli(self, *args, code=0):
        with redirect_stdout(StringIO()) as out:
            result = main(["--root", str(self.root), "--portable", *args])
        self.assertEqual(result, code, out.getvalue())
        return out.getvalue()

    def test_thresholds_and_symbols_in_source_only(self):
        self.put("small.go", "//\n" * 699)
        self.put("first.tsx", "//\n" * 699 + "export function Sale() {}")
        self.put("exact.py", "\ufeff" + "# teste\r\n" * 1000)
        self.put("long.ts", "function one() {}\nfunction two() {\n}\nfunction three() {}\n"
                 + "function four() {\n" + "//\n" * 995 + "}\n")
        for p in ("vendor/tool.cs", "package-lock.json", ".next/large.js", "nested/app.min.js"):
            self.put(p, "\n" * 1100)
        project = Project(self.root, persist=False)
        rows = audit(project)
        self.assertEqual([(r["path"], r["lines"], r["level"]) for r in rows],
                         [("long.ts", 1001, "error"), ("exact.py", 1000, "warning"),
                          ("first.tsx", 700, "warning")])
        self.assertEqual(rows[0]["symbols"], ["four", "two", "one"])
        self.assertEqual(audit(project, paths={"exact.py", "package-lock.json"}), [rows[1]])
        report = json.loads(self.cli("check", "--all", "--json", code=1))
        self.assertEqual([r["rule"] for r in report["findings"]], ["teto_linhas", "tamanho", "tamanho"])
        self.assertEqual(report["status"], "violacao")
        self.assertEqual(report["coverage"]["mode"], "sem_fronteiras")
        self.assertFalse((self.root/".baliza").exists())
        health = json.loads(self.cli("health", "--limit", "1", "--json"))
        self.assertEqual(health["limits"], rows[:1])
        self.assertEqual(health["totals"]["limits"], 3)
        self.assertIn("long.ts · 1001 linhas", self.cli("health", "--format", "text"))

    def test_valid_manifest_only_honors_exact_exclusions(self):
        for path in ("src/generated.py", "tests/generated.py"):
            self.put(path, "#\n" * 1001)
        exception = dict(kind="fixture", path="tests/generated.py", reason="Amostra de importação")
        self.put("architecture.json", json.dumps(dict(schema=1, modules=[], exceptions=[exception])))
        project = Project(self.root, persist=False)
        self.assertEqual([r["path"] for r in audit(project)], ["src/generated.py"])
        self.put("architecture.json", "invalid")
        self.assertEqual(len(audit(project)), 2)

    def test_omitted_input_is_visible_in_both_formats(self):
        self.put("app.ts", "const a = 1;\n")
        self.put("incomplete.rs", "\x00\n" * 1001)
        self.assertIn("Arquivos omitidos · 1", self.cli("check", "--all", "--format", "text"))
        data = json.loads(self.cli("check", "--all"))
        self.assertEqual(data["coverage"]["skipped"], ["incomplete.rs"])
        self.assertEqual(data["status"], "sem_fronteiras")

    def test_previous_debt_is_quiet_until_growth(self):
        self.put("app.ts", "const n = 1;" + "\r\n" * 1005)
        self.put("border.css", "/* first */" + "\n" * 700)
        self.put("unrelated.js", "const n = 1;" + "\n" * 1111)
        self.commit()
        self.put("app.ts", "const n = 2;" + "\r\n" * 1003)
        self.put("border.css", "/* second */" + "\n" * 700)
        self.assertFalse(json.loads(self.cli("check", "--editing"))["findings"])
        result = json.loads(self.cli("check", "--test-status"))
        self.assertEqual([r["severity"] for r in result["findings"]], ["dívida", "aviso"])
        self.assertEqual(result["status"], "sem_fronteiras")
        health = json.loads(self.cli("health", "--changed", "--json"))
        self.assertEqual([r["path"] for r in health["limits"]], ["app.ts", "border.css"])
        self.put("app.ts", "const n = 2;" + "\n" * 1006)
        self.put("border.css", "/* second */" + "\n" * 701)
        self.put("new.rs", "fn go() {}" + "\n" * 1001)
        result = json.loads(self.cli("check", "--editing", code=1))
        self.assertEqual([r["rule"] for r in result["findings"]],
                         ["legado_desmembrar", "teto_linhas", "tamanho"])
        self.assertTrue(result["findings"][0]["note"].startswith("1006 linhas"))

    def test_import_and_pressure_share_the_baseline(self):
        header = "import {old} from './absent';\n"
        self.put("app.ts", header + "//\n" * 698)
        self.commit()
        self.put("app.ts", header + "import {fresh} from './new';\n" + "//\n" * 698)
        report = json.loads(self.cli("check", "--editing"))
        self.assertEqual([r["rule"] for r in report["findings"]], ["tamanho", "import_local"])
        self.assertIn("./new", report["findings"][1]["note"])

    def test_hook_warns_once_then_blocks_a_new_violation(self):
        self.put("app.ts", "const a = 1;\n")
        self.commit()
        base = git(self.root, "rev-parse", "HEAD").decode().strip()

        def hook(name="PostToolUse"):
            event = dict(cwd=str(self.root), hook_event_name=name, session_id="size-test")
            return event_result(self.root, base, name, event, portable=True)

        self.put("app.ts", "const a = 2;" + "\n" * 700)
        self.assertIn("tamanho", hook()["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(hook(), {})
        self.put("app.ts", "const a = 3;" + "\n" * 1001)
        self.assertIn("teto_linhas", hook()["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(hook("Stop")["decision"], "block")
        self.put("app.ts", "const a = 4;" + "\n" * 1000)
        self.assertNotIn("decision", hook("Stop"))
