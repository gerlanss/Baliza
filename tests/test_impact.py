"""Local and indirect links without executing the analyzed project."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

from baliza.__main__ import main
from baliza.impact import build_links, impact, op_key, render
from baliza.index import collect
from baliza.manifest import load


class Impact(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.put("orders/__init__.py", "from .api import run as execute")
        self.put("orders/api.py", """\
            from . import moves

            def run(command, value):
                if command in ("ship", "cancel"):
                    moves.validate(value)
                return choose(value, action=command)

            def choose(value, action):
                if action == "ship": return moves.dispatch(value)
                if action == "cancel": return moves.undo(value)
                if action == "list": return []
        """)
        self.put("orders/moves.py", """\
            raise RuntimeError("não execute")
            import stock as store
            from stock import record as append

            def validate(value):
                if value['kind'] != 'item': raise ValueError()

            def dispatch(value):
                append(value)
                store.available(value)
                return sql("UPDATE lots SET units = 0")

            def undo(value):
                return sql("SELECT units FROM lots")
        """)
        self.put("stock/__init__.py", "from .book import available, record")
        self.put("stock/book.py", """\
            def record(value):
                return sql("INSERT INTO events VALUES (1)")

            def available(value):
                return sql("SELECT units FROM lots")
        """)
        self.put("suite/test_api.py", """\
            from orders import execute as run
            from stock import record as insert

            class Api:
                def submit(self, which):
                    return run(which, "ship")

                def test_transfer(self):
                    self.submit("ship")
                    self.submit("cancel")
                def test_cancel(self): self.submit("cancel")

                def test_list(self): run("list", "ship")

            class Other:
                def submit(self, which): pass
                def test_other(self): self.submit("ship")

            # baliza: decisão O diário é permanente.
            def test_record(): insert(None)
        """)
        self.put("architecture.json", json.dumps(dict(schema=1, modules=[
            dict(name=mod, root=mod, entry=f"{mod}/__init__.py", tests=["suite"],
                 public=public, depends=depends, responsibility="Operações.")
            for mod, public, depends in [("orders", ["execute"], ["stock"]),
                                         ("stock", ["available", "record"], [])]])))
        self.man = load(self.root)

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(dedent(text), encoding="utf8")

    def query(self, file="orders/moves.py", **kwargs):
        return impact(self.man, collect(self.man), file, **kwargs)

    def test_indexed_links_follow_only_matching_action_and_argument(self):
        index = collect(self.man)
        links = build_links(self.man, index)
        by_name = {op["symbol"]: op_key(op) for op in index["orders/moves.py"]["ops"]}
        test, = links.tests[by_name["dispatch"]]
        self.assertEqual(test[2], "Api.test_transfer")
        self.assertEqual(links.test_lines[by_name["dispatch"], test], {9})
        self.assertEqual(links.test_lines[by_name["undo"], test], {10})
        self.assertEqual({key[2] for key in links.tests[by_name["validate"]]},
                         {"Api.test_transfer", "Api.test_cancel"})
        self.assertEqual(links.writers["lots"], {by_name["dispatch"]})
        self.assertIn(by_name["undo"], links.tables["lots"])
        self.assertEqual(links.guards["field:kind"], {by_name["validate"]})
        self.assertEqual({key[3] for key in links.outgoing[by_name["dispatch"]]}, {"record", "available"})

    def test_direct_uses_and_public_entry_are_distinct(self):
        data = self.query(symbol="dispatch")
        self.assertEqual(data, json.loads(json.dumps(data)))
        self.assertEqual({d["public"][0] for d in data["dependencies"]},
                         {"stock.available", "stock.record"})
        self.assertEqual(data["consumers"][0]["symbol"], "ship")
        self.assertEqual(data["consumers"][0]["depth"], 1)
        self.assertIn("orders.execute", render(data))
        self.assertEqual(data["tables"], [dict(name="lots", access="write", other_writers=0, other_readers=2)])
        self.assertEqual([t["symbol"] for t in data["tests"]], ["Api.test_transfer"])
        note, = data["decisions"]
        self.assertEqual(note["via"]["public"], ["stock.record"])
        self.assertIn("O diário é permanente.", render(data))
        self.assertNotIn("SELECT", render(data))
        self.assertEqual(self.query(line=9), data)

    def test_class_methods_and_annotations_use_their_own_scope(self):
        self.put("suite/test_other.py", """\
            from orders import execute
            class Client:
                # baliza: pendente Antecipar | Devolver
                def test_one(self):
                    execute("cancel", None)

            class Other:
                def test_two(self):
                    execute("ship", None)
        """)
        data = self.query("suite/test_other.py", symbol="Client")
        self.assertEqual([row["symbol"] for row in data["tests"]], ["Client.test_one"])
        self.assertEqual(data["decisions"][0]["pending"], ["Antecipar", "Devolver"])
        self.assertNotIn("test_two", render(data))
        self.assertIn("orders.execute", render(data))
        data = self.query("orders/api.py", symbol="cancel")
        self.assertEqual(data["decisions"][0]["pending"], ["Antecipar", "Devolver"])
        self.assertNotIn("Antecipar", render(self.query("orders/api.py", symbol="ship")))

    def test_map_lambda_calls_nested_worker_without_linking_every_nested_function(self):
        self.put("suite/test_parallel.py", """\
            from orders import execute
            from concurrent.futures import ThreadPoolExecutor

            def test_parallel():
                def unused():
                    execute("cancel", 1)
                def worker(value):
                    return execute("ship", value)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    list(pool.map(lambda item: worker(item), [1, 2]))
        """)
        row, = [t for t in self.query(symbol="dispatch")["tests"] if t["symbol"] == "test_parallel"]
        self.assertEqual(row["call_line"], 10)
        self.assertNotIn("test_parallel", render(self.query(symbol="undo")))

    def test_limit_and_public_reexport(self):
        data = self.query("stock/__init__.py", symbol="record", limit=1)
        self.assertEqual(data["target"]["path"], "stock/book.py")
        self.assertGreater(data["totals"]["tests"], 1)
        self.assertEqual(len(data["tests"]), 1)
        self.assertIn("1 of ", render(data))

    def test_indirect_consumer_with_conflicting_literal_is_excluded(self):
        self.put("orders/__init__.py", """\
            from .api import run as execute

            def only_cancel():
                return execute("cancel", "ship")
        """)
        spec = json.loads((self.root / "architecture.json").read_text(encoding="utf8"))
        spec["modules"][0]["public"].append("only_cancel")
        self.put("architecture.json", json.dumps(spec))
        self.man = load(self.root)
        ship = self.query("orders/api.py", symbol="ship")
        cancel = self.query("orders/api.py", symbol="cancel")
        self.assertNotIn("orders.only_cancel", render(ship))
        self.assertIn("orders.only_cancel", render(cancel))

    def test_homonyms_are_not_linked_by_suffix_and_cycles_are_bounded(self):
        self.put("orders/unrelated.py", """\
            def dispatch(value): return dispatch(value)
            def record(value): pass
        """)
        self.put("suite/test_recursive.py", """\
            from orders.unrelated import dispatch
            def test_loop(): dispatch(1)
            def test_shadowed(dispatch): dispatch(1)
        """)
        result = self.query("orders/unrelated.py", symbol="dispatch")
        self.assertEqual([t["symbol"] for t in result["tests"]], ["test_loop"])
        self.assertFalse(self.query("orders/unrelated.py", symbol="record")["tests"])
        self.assertNotIn("test_loop", render(self.query(symbol="dispatch")))

    def test_invalid_targets_and_partial_results(self):
        self.put("orders/bad.py", "if x")
        for kwargs in (dict(file="../a.py"), dict(file="orders/bad.py"), dict(line=999),
                       dict(file="suite/test_api.py", symbol="submit"), dict(symbol="missing"),
                       dict(symbol="dispatch", line=10), dict(limit=0)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.query(**kwargs)
        self.assertEqual(self.query()["skipped"], 1)
        self.assertIn("Partial analysis", render(self.query()))

    def test_cli_and_cached_results_refresh_after_alias_change(self):
        argv = ["--root", str(self.root), "impact", "orders/moves.py", "--symbol", "dispatch"]
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main([*argv, "--json"]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["tests"])
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main([*argv, "--format", "text"]), 0)
        self.assertEqual(render(payload) + "\n", out.getvalue())
        self.put("orders/__init__.py", "def execute(action, value): pass")
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main([*argv, "--json"]), 0)
        self.assertFalse(json.loads(out.getvalue())["tests"])
