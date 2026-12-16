import ast
from pathlib import Path
import tempfile
import unittest

from baliza.concentration import observations
from baliza.explain import explain
from baliza.manifest import load
from baliza.rules import check
from experiments.cases import BASE, OPS, SOLUTIONS, TARGETS, TASKS, verify


class Calibration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write(BASE)

    def write(self, contents):
        for name, text in contents.items():
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_templates_and_targets(self):
        man = load(self.root)
        self.assertEqual(check(man, set(BASE), None, True), [])
        for task, (file, line) in TARGETS.items():
            refs = explain(man, file, line=line)["references"]
            if task == "cancel":
                self.assertTrue(any(ref.get("via") == "cancel_admission" and ref["kind"] == "test"
                                    for ref in refs))

    def test_acceptance_checks_and_control(self):
        for task in TASKS:
            with self.subTest(task=task):
                self.write(BASE)
                initial = verify(task, self.root)
                self.assertTrue(initial["regression"])
                self.assertFalse(all(initial.values()))
                self.write(SOLUTIONS[task])
                results = verify(task, self.root)
                self.assertTrue(all(results.values()), results)
                tree = ast.parse((self.root/OPS).read_text(encoding="utf-8"))
                notes = list(observations(tree, BASE[OPS].encode(), has_base=True))
                self.assertEqual(len(notes), int(task == "sale"))

    def test_unknown_source_is_refused_without_execution(self):
        self.write({OPS: "raise AssertionError('must not run')"})
        with self.assertRaises(ValueError):
            verify("sale", self.root)
