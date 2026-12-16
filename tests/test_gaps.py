"""Sinais de revisão de testes. Nenhum arquivo do projeto pode ser executado."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from baliza.__main__ import main
from baliza.gaps import analyze, render
from baliza.index import analyze_source, collect
from baliza.manifest import load


ENTRY = "shop/__init__.py"
SOURCE = "shop/inventory.py"
SUITE = "specs/test_inventory.py"
ROUTER = """\
    raise AssertionError("o diagnóstico nunca deve executar este arquivo")
    def run(verb, db, row):
        if verb == "bill":
            if row["until"] < today(): raise ValueError("uso interno")
            db.execute("UPDATE items SET units = units - 1")
        if verb == "ship":
            if row["until"] < today(): raise ValueError("uso interno")
            db.execute("UPDATE items SET units = units - 2")
"""
CASES = """\
    from shop import run as dispatch
    class Inventory:
        def invoice(self):
            dispatch("bill", self.db, self.row)
        def test_deadline(self):
            self.db.execute("UPDATE items SET until='2012-12-01'")
            with self.assertRaises(ValueError):
                self.invoice()
        def test_shipping(self):
            dispatch("ship", self.db, self.row)
"""


class Gaps(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        folder = TemporaryDirectory(dir="build")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.put(ENTRY, "from .inventory import run\n")
        self.put(SOURCE, ROUTER)
        self.put(SUITE, CASES)
        self.put("architecture.json", json.dumps(dict(schema=1, modules=[
            dict(name="shop", root="shop", public=["run"], entry=ENTRY,
                 tests=["specs"], responsibility="Exemplo.")])))
        self.man = load(self.root)

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(dedent(value), encoding="utf-8")

    def rows(self, **kwargs):
        return analyze(self.man, collect(self.man), **kwargs)

    def test_cli_opt_in_and_advisory_json(self):
        def health(*flags):
            with redirect_stdout(StringIO()) as stream:
                result = main(["--root", str(self.root), "health", "--json", *flags])
            self.assertEqual(result, 0)
            return json.loads(stream.getvalue())

        self.assertNotIn("test_gaps", health())
        report = health("--tests")
        self.assertEqual(report["totals"], {"test_gaps": 1, "skipped": 0})
        self.assertEqual(report["test_gaps"], self.rows())
        self.assertIn("cobertura", report["note"])

    def test_peer_action_and_wrapper_alias_locate_specific_example(self):
        row, = self.rows()
        self.assertEqual((row["path"], row["line"], row["symbol"]), (SOURCE, 6, "ship"))
        example, = row["examples"]
        self.assertEqual(example["test"], dict(path=SUITE, line=8, symbol="Inventory.test_deadline"))
        self.assertEqual(example["peer"]["symbol"], "bill")
        self.assertEqual(example["guard"], "field:until")
        self.assertEqual(row["evidence"], "candidate")
        output = render([row])
        self.assertIn("items.until", output)
        self.assertIn(SUITE + ":8", output)
        self.assertNotIn("uso interno", json.dumps(row))
        self.assertNotIn("2012", json.dumps(row))
        self.assertFalse((self.root / ".baliza").exists())

    def test_existing_rejection_suppresses_only_the_operation_it_exercises(self):
        self.put(SUITE, CASES + """\
            self.db.execute("UPDATE items SET until='2013-01-01'")
            with self.assertRaises(ValueError):
                dispatch("ship", self.db, self.row)
""")
        self.assertEqual(self.rows(), [])
        self.put(SUITE, CASES + """\
            self.db.execute("UPDATE items SET until='2013-01-01'")
            with self.assertRaises(ValueError):
                self.invoice()
""")
        self.assertEqual([r["symbol"] for r in self.rows()], ["ship"])

    def test_name_alone_broken_suite_and_unrelated_assertion_are_silent(self):
        self.put(SUITE, CASES.replace("self.invoice()", "other()"))
        self.assertEqual(self.rows(), [])
        self.put(SUITE, CASES.replace("with self.assertRaises(ValueError):", "if True:"))
        self.assertEqual(self.rows(), [])
        self.put(SUITE, CASES.replace("self.db.execute(", "def unused(): self.db.execute("))
        self.assertEqual(self.rows(), [])
        self.put(SUITE, CASES)
        self.put("specs/test_more.py", "def broken(\n")
        self.assertEqual(self.rows(), [])

    def test_same_table_or_guard_alone_is_not_a_peer(self):
        self.put(SOURCE, ROUTER.replace("UPDATE items", "UPDATE other", 1))
        self.assertEqual(self.rows(), [])
        self.put(SOURCE, ROUTER.replace(" < today()", " > today()", 1))
        self.assertEqual(self.rows(), [])
        self.put(SOURCE, ROUTER)
        self.put(SUITE, CASES.replace("SET until", "SET units"))
        self.assertEqual(self.rows(), [])

    def test_only_changed_operation_and_no_debt_from_position(self):
        def snapshot(text):
            return analyze_source(SOURCE, dedent(text), fingerprint=True)
        self.assertEqual(self.rows(previous={}), [])
        self.assertEqual(self.rows(previous={SOURCE: snapshot("def syntax(")}), [])
        self.assertEqual([r["symbol"] for r in self.rows(previous={SOURCE: None})], ["ship"])
        current = collect(self.man)
        current[SOURCE].update(snapshot(ROUTER))
        def changed(old):
            return analyze(self.man, current, previous={SOURCE: snapshot(old)})
        self.assertEqual(changed("# comentário\n\n" + dedent(ROUTER)), [])
        self.assertEqual(changed(ROUTER.replace("units - 1", "units - 9")), [])
        self.assertEqual([r["symbol"] for r in changed(ROUTER.replace("units - 2", "units - 9"))], ["ship"])

    def test_non_sql_functions_share_guard_and_resolved_writer(self):
        self.put(ENTRY, "from .inventory import ship, bill\n")
        self.put(SOURCE, """\
            def save(row): pass
            def ship(row):
                if row["units"] < 1: raise ValueError()
                save(row)
            def bill(row):
                if row["units"] < 1: raise ValueError()
                save(row)
        """)
        self.put(SUITE, """\
            import shop
            def test_edge():
                with pytest.raises(ValueError):
                    shop.bill({"units": -1})
        """)
        row, = self.rows()
        self.assertEqual(row["symbol"], "ship")
        self.assertEqual(row["examples"][0]["kind"], "argument")
        self.assertIn("units", row["note"])

    def test_permission_and_concurrent_calls_require_concrete_anchors(self):
        self.put(SUITE, """\
            from shop import run
            async def test_billing():
                with pytest.raises(PermissionError):
                    run("bill", db, item)
                result = await asyncio.gather(run("bill", db, item), run("bill", db, item))
                assert len(result) == 2
        """)
        row, = self.rows()
        self.assertEqual(row["symbol"], "ship")
        self.assertEqual({item["kind"] for item in row["examples"]}, {"role", "concurrency"})
        self.put(SUITE, """\
            from shop import run
            async def test_unrelated():
                run("bill", db, item)
                with pytest.raises(PermissionError):
                    other()
                await asyncio.gather(other(), other())
                assert count == 2
        """)
        self.assertEqual(self.rows(), [])
