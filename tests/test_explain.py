"""Independent context examples. The source files must never be executed."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
from textwrap import dedent
import unittest

from baliza.__main__ import main
from baliza.explain import explain, render
from baliza.manifest import load, with_header


ROUTER = """\
raise AssertionError('the source must only be parsed')
def execute(action):
    return dispatch(action)

def dispatch(action):
    if action == 'close_stay':
        if active('invoice', 'stay_key'):
            raise ValueError('open')
    elif action == 'cancel_invoice':
        clear('invoice', 'stay_key')
        return restore('lot')
    elif action == 'read':
        return all_rows()
"""

TESTS = """\
from shop import execute as run

def test_cancel_invoice_by_name_only():
    print('cancel_invoice')

def test_correction():
    run('cancel_invoice')

# baliza: decisão Corrigir o lançamento deve preservar o consumo real.
def test_stay():
    run('consume')
    run('close_stay')
"""


class Explain(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.put("shop/__init__.py", "from .actions import execute\n")
        self.put("shop/actions.py", ROUTER)
        self.put("suite/cases.py", TESTS)
        self.put("architecture.json", json.dumps({
            "schema": 1,
            "modules": [{"name":"shop", "root":"shop", "entry":"shop/__init__.py",
                         "public":["execute"], "tests":["suite"],
                         "responsibility":"Faturamento."}]}))
        self.man = load(self.root)

    def put(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(dedent(text), encoding="utf-8")

    def test_map_keeps_original_contract_for_file_and_test(self):
        header = self.man.header(self.man.modules["shop"])
        for path in ("shop/actions.py", "suite/cases.py"):
            self.assertEqual(render(explain(self.man, path)), header)

    def test_exact_legacy_header_remains_valid_but_manual_edits_are_stale(self):
        module = self.man.modules["shop"]
        source = self.man.path(module.entry).read_text(encoding="utf-8")
        legacy = with_header(source, self.man.header(module, language="pt"))
        self.assertTrue(self.man.header_matches(legacy, module))
        self.put(module.entry, legacy)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["--root", str(self.root), "headers"]), 0)
            self.assertEqual(json.loads(output.getvalue())["stale"], [])
        self.put(module.entry, legacy.replace("# Módulo: shop", "# Módulo: changed"))
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["--root", str(self.root), "headers"]), 1)
            self.assertEqual(json.loads(output.getvalue())["stale"], [module.entry])

    def test_line_and_operation_find_related_guard_and_indirect_test(self):
        data = explain(self.man, "shop/actions.py", line=9)
        self.assertEqual(data, explain(self.man, "shop/actions.py", symbol="cancel_invoice"))
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertEqual(data["target"]["public"], ["shop.execute"])
        guard, direct, indirect = data["references"]
        self.assertEqual((guard["symbol"],guard["line"]), ("close_stay",6))
        self.assertIn("active(", guard["snippet"])
        self.assertEqual((direct["symbol"],direct["line"]), ("test_correction",6))
        self.assertEqual(indirect["symbol"], "test_stay")
        self.assertEqual(indirect["via"], "close_stay")
        self.assertIn("preservar o consumo", indirect["decision"])
        self.assertTrue(all(r["evidence"]=="candidate" for r in data["references"]))
        self.assertNotIn("by_name_only", render(data))
        self.assertIn("indirect link", render(data))
        self.assertEqual(explain(self.man, "shop/actions.py", line=11)["target"]["symbol"],
                         "cancel_invoice")

    def test_cli_json_and_text_use_the_same_references(self):
        args = ["--root",str(self.root),"explain","shop/actions.py"]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main([*args,"--json","--symbol","cancel_invoice"]), 0)
            data = json.loads(output.getvalue())
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main([*args,"--format","text","--line","9"]), 0)
            self.assertEqual(output.getvalue(), render(data)+"\n")

    def test_other_export_with_same_name_and_literal_is_not_a_test_reference(self):
        self.put("shop/__init__.py", "from .other import execute\n")
        self.put("shop/other.py", "def execute(action): return action\n")
        data = explain(self.man, "shop/actions.py", symbol="cancel_invoice")
        self.assertEqual(data["target"]["public"], [])
        self.assertFalse(any(ref["kind"]=="test" for ref in data["references"]))

    def test_no_proof_from_similar_name_or_message(self):
        self.put("suite/cases.py", TESTS.split("def test_correction")[0])
        data = explain(self.man, "shop/actions.py", symbol="cancel_invoice")
        self.assertFalse(any(r["kind"]=="test" for r in data["references"]))
        self.assertIn("undetermined", render(data))

    def test_pending_alternatives_are_not_treated_as_a_decision(self):
        self.put("suite/cases.py",TESTS.replace("decisão Corrigir o lançamento deve preservar o consumo real.",
                                               "pendente Corrigir o registro | Preservar a cobrança"))
        data = explain(self.man, "shop/actions.py", line=9)
        pending = data["references"][2]
        self.assertNotIn("decision", pending)
        self.assertEqual(pending["pending"], ["Corrigir o registro", "Preservar a cobrança"])
        self.assertIn("Pending decision",render(data))
        self.assertIn("return restore('lot')",data["target"]["excerpt"])

    def test_english_decision_and_pending_aliases(self):
        older = "decisão Corrigir o lançamento deve preservar o consumo real."
        for comment, expected in (
            ("decision Preserve the original consumption", {"decision": "Preserve the original consumption"}),
            ("pending Fix the record | Preserve the charge", {"pending": ["Fix the record", "Preserve the charge"]}),
        ):
            with self.subTest(comment=comment):
                self.put("suite/cases.py", TESTS.replace(older, comment))
                row = explain(self.man, "shop/actions.py", line=9)["references"][2]
                self.assertEqual({key: row[key] for key in ("decision", "pending") if key in row}, expected)

    def test_match_literal_and_symbol_have_limited_references(self):
        self.put("shop/actions.py", """\
            def execute(action):
                match action:
                    case "cancel_invoice":
                        return 42
                    case _:
                        return 0
        """)
        self.put("suite/cases.py", "import shop as s\n" + "".join(
            f"def test_{i}(): s.execute(action='cancel_invoice')\n" for i in range(7)))
        for symbol in ("execute", "cancel_invoice"):
            data = explain(self.man, "shop/actions.py", symbol=symbol)
            self.assertEqual([ref["line"] for ref in data["references"]], [2,3,4])
            self.assertIn("s.execute(", render(data))

    def test_ambiguous_symbol_bad_line_and_invalid_file(self):
        self.put("shop/worker.py", """\
            class A:
                def run(self): pass
            class B:
                async def run(self): pass
        """)
        self.assertEqual(explain(self.man, "shop/worker.py", symbol="B.run")["target"]["line"], 4)
        for kwargs in (dict(line=-1), dict(line=5), dict(symbol="missing"), dict(symbol="run"),
                       dict(line=1, symbol="run")):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                explain(self.man, "shop/worker.py", **kwargs)
        self.put("shop/broken.py", "if broken\n")
        with self.assertRaises(ValueError):
            explain(self.man, "shop/broken.py", line=1)
        data = explain(self.man, "shop/actions.py", symbol="dispatch")
        self.assertEqual(data["skipped"], 1)
        self.assertEqual(data["references"][0]["symbol"], "execute")
        self.assertEqual(data["references"][0]["evidence"], "observed")

    def test_confined_input_and_unrelated_test_path(self):
        self.put("other.py", "pass\n")
        for path in ("../else.py", "shop/../other.py", "shop/missing.py", "other.py"):
            with self.assertRaises(ValueError):
                explain(self.man, path, line=1)
