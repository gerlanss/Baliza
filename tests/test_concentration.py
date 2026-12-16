import ast
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from baliza.concentration import decisions, observations
from baliza.git_scope import scope
from baliza.manifest import load
from baliza.rules import check


def dispatch(total, local, *, match=False, selector="action", name="perform"):
    lines = [f"def {name}(action):"]
    if match:
        lines.append(f"    match {selector}:")
    for i in range(total):
        if match:
            condition = f"        case 'op{i}'"
        else:
            condition = f"    {'elif' if i else 'if'} {selector} == 'op{i}'"
        body = "audit(); return run()" if i < local else "return run()"
        lines.append(f"{condition}: {body}")
    return "\n".join(lines) + "\n"


def warnings(source, previous=None):
    old = previous.encode() if previous is not None else None
    return list(observations(ast.parse(source), old, has_base=True))


class Concentration(unittest.TestCase):
    def test_clinic_shape_and_match_equivalent(self):
        for match in (True, False):
            source = dispatch(31, 27, match=match)
            note, = warnings(source)
            self.assertIn("Linha 1: perform() trata 31 alternativas de action, 27", note)
            self.assertNotIn("Sem base", note)
            self.assertEqual(warnings(source, dispatch(31, 27)), [])

    def test_threshold_delegation_and_distinct_literals(self):
        for match in (True, False):
            self.assertFalse(warnings(dispatch(40, 0, match=match)))
            self.assertFalse(warnings(dispatch(9, 9, match=match)))
            self.assertFalse(warnings(dispatch(11, 5, match=match)))
            self.assertTrue(warnings(dispatch(10, 5, match=match)))
            self.assertFalse(warnings(dispatch(10, 10, match=match).replace("op9", "op0")))

    def test_scopes_and_selectors_stay_separate(self):
        outer = dispatch(6, 6) + dispatch(6, 6, selector="other").split("\n", 1)[1]
        inner = textwrap.indent(dispatch(6, 6, name="nested"), "    ")
        self.assertFalse(warnings(outer + inner))
        method = "class Api:\n" + textwrap.indent("async " + dispatch(10, 5, selector="self.action"), "    ")
        self.assertIn("Api.perform() trata 10 alternativas de self.action", warnings(method)[0])
        source = outer + textwrap.indent(dispatch(10, 7, name="nested"), "    ")
        self.assertIn("perform.nested()", warnings(source)[0])

    def test_only_literal_equality_and_literal_patterns(self):
        self.assertFalse(warnings(dispatch(12, 11).replace(" == ", " != ")))
        self.assertFalse(warnings(dispatch(12, 11).replace(" == ", " == value or action == ")))
        self.assertFalse(warnings(dispatch(12, 11, match=True).replace("case 'op", "case Code.op").replace("':", ":")))
        tree = ast.parse("def f(action):\n    if 'a' == action: run()\n    if action == 'a': run(); done()")
        self.assertEqual(decisions(tree)[("f", "action")].local, 1)

    def test_growth_only_and_unreadable_baseline(self):
        old = dispatch(12, 9)
        self.assertFalse(warnings("# comment\n\n" + old.replace(" == ", "=="), old))
        self.assertFalse(warnings(dispatch(12, 8), old))
        self.assertFalse(warnings(dispatch(13, 8), old))
        self.assertFalse(warnings(dispatch(13, 9), old))
        self.assertTrue(warnings(dispatch(12, 10), old))
        self.assertFalse(warnings(dispatch(10, 5), dispatch(9, 5)))
        self.assertIn("Sem base comparável", warnings(old, "def broken(")[0])

    def test_clinic_growth_only_alerts_when_local_logic_increases(self):
        for match in (False, True):
            with self.subTest(match=match):
                base = dispatch(31, 27, match=match)
                local = dispatch(33, 29, match=match)
                delegated = dispatch(33, 27, match=match)
                self.assertIn("33 alternativas de action, 29", warnings(local, base)[0])
                self.assertEqual(warnings(delegated, base), [])
                self.assertEqual(warnings(delegated, local), [])
                self.assertEqual(warnings(dispatch(10, 5, match=match), dispatch(9, 5, match=match)), [])
                self.assertTrue(warnings(dispatch(10, 6, match=match), dispatch(9, 5, match=match)))

    def test_git_comparison_and_read_only_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(Path(__file__).resolve().parents[1] / "example", root)
            path = "orders/actions.py"
            source = root / path
            source.write_text(dispatch(12, 10), encoding="utf-8")
            for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "baseline"]):
                subprocess.run(["git", "-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
                                "-c", "commit.gpgsign=false", "-c", "core.hooksPath=unused", *args],
                               cwd=root, check=True, capture_output=True)
            man = load(root)
            source.write_text("\n" + dispatch(12, 10), encoding="utf-8")
            paths, ref = scope(root, "HEAD", False)
            self.assertEqual(paths, {path})
            self.assertEqual(check(man, paths, ref, concentration=True), [])
            source.write_text(dispatch(12, 11), encoding="utf-8")
            self.assertEqual(check(man, paths, ref), [])
            with patch("baliza.rules.before", return_value=dispatch(12, 10).encode()) as read:
                row, = check(man, paths, ref, concentration=True)
                read.assert_called_once_with(man.workspace, ref, path)
            self.assertEqual((row["severity"], row["rule"], row["path"]), ("aviso", "concentracao_logica", path))
            self.assertEqual(check(man, set(), ref, concentration=True), [])
            files, ref = scope(root, "HEAD", True)
            analyzed = set()
            row, = check(man, files, ref, audit=True, concentration=True, analyzed=analyzed)
            self.assertIn("Sem base comparável", row["note"])
            self.assertIn(path, analyzed)
            self.assertNotIn("tests/test_checkout.py", analyzed)
            self.assertFalse((root / ".baliza").exists())


if __name__ == "__main__":
    unittest.main()
