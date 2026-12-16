"""Faixas independentes de nomes de campos, domínio e implementação de transporte."""
import ast
import json
from pathlib import Path
from textwrap import indent
import unittest
from unittest.mock import patch

from baliza import advice, scenarios
from baliza.bounds import calculation
from baliza.portable import Project


def sample(signature, logic, calls):
    module = "def " + signature + ":\n" + indent(logic, "    ")
    tests = "import model as lib\n\ndef test_values():\n" + indent(calls, "    ")
    p = Project(Path.cwd(), snapshot=({"model.py": module, "tests/test_model.py": tests}, []),
                persist=False)
    p.records = json.loads(json.dumps(p.records))
    return p


class CalculatedBounds(unittest.TestCase):
    def test_acceptance_and_rejection_have_the_same_boundary_values(self):
        for predicate in ("-2 < heat - offset < 9", "9 > heat - offset and heat - offset > -2",
                          "heat - offset <= -2 or heat - offset >= 9"):
            p = sample("tolerance(heat, offset)", "return " + predicate, "lib.tolerance(6, 7)")
            row, = scenarios.audit(p)
            self.assertEqual(row["gaps"], 4)
            self.assertEqual({s["name"] for s in row["scenarios"] if s["status"] == "observed"},
                             {"heat - offset > -2", "heat - offset < 9"})

    def test_reassigned_argument_is_only_checked_as_a_difference(self):
        for annotation in ("", ": int"):
            logic = f"end{annotation} = end - start\nif end < 5:\n    return False\nreturn True"
            p = sample("exposure(end, start)", logic,
                       "x = 23\nlib.exposure(24, 20)\nx += 2\nlib.exposure(x, 20)\nlib.exposure(26, 20)")
            row, = scenarios.audit(p)
            self.assertEqual({s["name"] for s in row["scenarios"]},
                             {"end - start < 5", "end - start = 5", "end - start > 5"})
            self.assertEqual(row["gaps"], 0)

    def test_shadowed_import_is_not_evidence_for_another_function(self):
        p = sample("duration(end, start)", "return end - start < 5",
                   "import other as lib\nlib.duration(25, 20)")
        self.assertEqual(scenarios.audit(p), [])

    def test_permutations_preserve_the_same_interval(self):
        for low, high in [(-42, -6), (-1, 6), (0, 1), (19, 73), (0, 2**40)]:
            calc = ast.parse("margin: int = available - reserved").body[0]
            conditions = [f"not {low} <= margin <= {high}", f"not {high} >= margin >= {low}",
                          f"not (margin >= {low} and margin <= {high})"]
            for lower in (f"margin < {low}", f"{low} > margin"):
                for upper in (f"margin > {high}", f"{high} < margin"):
                    conditions.extend([lower + " or " + upper, upper + " or " + lower])
            for test in conditions:
                with self.subTest(test=test):
                    result = calculation(calc, ast.parse(test, mode="eval").body)
                    self.assertIs(result[0], calc.value)
                    self.assertEqual(result[1], {"lower": (low, True), "upper": (high, True)})

    def test_capacity_limit_and_full_examples_across_aliases(self):
        calls = "lib.reserve(6, 3)\nlib.reserve(5, 7)\nlib.reserve(13, 2)\nlib.reserve(14, 2)"
        logic = "left = places - seats\nif left < 0 or 11 < left:\n    raise ValueError()\nreturn left"
        before = sample("reserve(places, seats)", logic, calls)
        row, = scenarios.audit(before)
        self.assertEqual([s["name"] for s in row["scenarios"] if s["status"] == "missing"],
                         ["places - seats = 0"])
        after = sample("reserve(places, seats)", logic, calls + "\nlib.reserve(seats=4, places=4)")
        with patch("baliza.review.baseline", return_value=([], None)):
            hint, = advice.validation(before, set(before.files), "HEAD")
            self.assertIn("places - seats = 0", hint["note"])
            self.assertNotIn("estoque", hint["note"])
            self.assertEqual(advice.validation(after, set(after.files), "HEAD"), [])

    def test_temperature_with_negative_lower_bound_and_nonzero_upper(self):
        p = sample("calibrate(reading, offset=1)", "return not -20 <= reading + offset < 40",
                   "lib.calibrate(-24)\nlib.calibrate(-21)\nlib.calibrate(12)\nlib.calibrate(48, -6)")
        row, = scenarios.audit(p)
        self.assertEqual([s["name"] for s in row["scenarios"] if s["status"] == "missing"],
                         ["reading + offset = 40"])

    def test_dynamic_inputs_do_not_trigger_an_automatic_hint(self):
        for value in ["load()", "True", "None", "2.5", "'4'"]:
            p = sample("budget(funds, fee)", "net = funds - fee\nreturn net < 3",
                       f"lib.budget(10, {value})")
            row, = scenarios.audit(p)
            self.assertEqual(row["confidence"], "medium")
            self.assertEqual(row["gaps"], 0)
            self.assertFalse(advice.validation(p, set(p.files), "HEAD"))

    def test_no_rule_when_data_flow_or_comparison_is_ambiguous(self):
        for body in ("used = convert(a) + b\nreturn used < 0",
                     "used = a + b\nused = 13\nreturn used < 0",
                     "used = a + b\nreturn used < 0 or something()",
                     "used = a + b\nreturn used < 0 or used > maximum",
                     "used = a + b\nreturn used < 0 or used > -4",
                     "used = a + b\nreturn used < 0 and used > 3",
                     "used = a + b\nreturn used < 0 or (used := 5) > 4"):
            with self.subTest(body=body):
                self.assertFalse(scenarios.audit(sample("calculate(a, b)", body, "lib.calculate(1, 3)")))
