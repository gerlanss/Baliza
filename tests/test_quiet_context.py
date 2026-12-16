"""Contexto relevante, consultas incrementais e silêncio com sessão explícita."""
from contextlib import closing, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
from textwrap import dedent
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza.hook_runtime import describe, edit_changes
from baliza.index import DATABASE, collect, local_cache
from baliza.manifest import load, with_header
from baliza.memory import MAX_QUERIES, TTL
from test_performance import CONSUMER, PROVIDER


SUITE = """\
from shop import run as perform
import shipping as delivery
import billing
class ShippingPolicy:
    def send(self):
        perform('ship', 'value')
    # baliza: decisão A reserva continua válida no último dia.
    def test_ship(self):
        self.send()
    # baliza: pendente Liberar saldo | Manter reserva
    def test_cancel(self):
        delivery.run()
class Billing:
    def test_other(self):
        billing.run()
"""


class QuietContext(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.db = self.root / DATABASE
        self.suite = "suite/test_shared.py"
        self.query = ("explain", self.suite, "--symbol", "ShippingPolicy")
        modules = []
        for name in ("shop", "shipping", "billing", "ledger"):
            entry = name + "/__init__.py"
            self.put(entry, "def run(): pass\n")
            modules.append(dict(name=name, root=name, entry=entry, public=["run"],
                                responsibility="Teste.", tests=["suite"]))
        modules[0].update(caveat="Conferir a reserva.", depends=["ledger"])
        modules[-1]["public"] = ["list_payments"]
        self.put("shop/__init__.py", "from .orders import execute as run\n")
        self.put("shop/orders.py", """\
            def execute(action, label):
                if action == 'refund': return 42
                if action == 'read': return 1
        """)
        self.put("ledger/__init__.py", "from .journal import fetch as list_payments\n")
        self.put("ledger/journal.py", PROVIDER)
        self.put(self.suite, SUITE)
        self.put("architecture.json", json.dumps(dict(schema=1, modules=modules)))
        self.man = load(self.root)
        for mod in self.man.modules.values():
            self.put(mod.entry, with_header(self.man.path(mod.entry).read_text(encoding="utf-8"),
                                             self.man.header(mod)))
        env = patch("baliza.memory.os")
        self.env = env.start()
        self.env.getenv.return_value = None
        self.addCleanup(env.stop)

    def put(self, path, content):
        file = self.root / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(dedent(content), encoding="utf-8")

    def cli(self, *args):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["--root", str(self.root), *args]), 0)
        return json.loads(out.getvalue()) if "--json" in args else out.getvalue()

    def test_shared_test_uses_only_its_methods_and_helpers(self):
        msg = self.cli(*self.query)
        self.assertIn("shop, shipping", msg)
        self.assertNotIn("billing", msg)
        self.assertNotIn("test_other", msg)
        self.assertIn("último dia", msg)
        self.assertIn("Liberar saldo | Manter reserva", msg)
        self.assertLess(len(msg.encode()), 300)
        data = self.cli(*self.query, "--json")
        self.assertEqual(len(data["declared"]), 4)
        self.assertEqual(data["focus"]["cases"][0]["calls"], ["shop.run"])
        self.assertEqual(self.cli(*self.query, "--full").count("# Módulo:"), 4)
        self.assertIn("test_other", self.cli("explain", self.suite))
        self.assertEqual(msg, self.cli(*self.query))

    def test_session_delta_json_full_expiry_and_privacy(self):
        args = (*self.query, "--session", "private-session")
        with patch("baliza.memory.time", return_value=100):
            first = self.cli(*args)
            self.assertEqual(self.cli(*args), "")
            self.assertEqual(first, self.cli(*self.query, "--session", "another"))
            self.assertIn("# Módulo:", self.cli(*args, "--full"))
            self.assertEqual(len(self.cli(*args, "--json")["declared"]), 4)
            self.put(self.suite, SUITE.replace("último dia", "dia do vencimento"))
            change = self.cli(*args)
            self.assertIn("dia do vencimento", change)
            self.assertNotIn("Liberar saldo", change)
            self.assertEqual(self.cli(*args), "")
        with patch("baliza.memory.time", return_value=101+TTL):
            self.assertIn("Liberar saldo", self.cli(*args))
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute("SELECT * FROM seen_context").fetchall()
        self.assertEqual(len(rows), 1)
        for value in ("private-session", "vencimento", self.suite, "ShippingPolicy"):
            self.assertNotIn(value, str(rows))

    def test_memory_is_bounded_and_optional(self):
        with patch.object(self.env, "getenv", return_value="local"):
            query = ("impact", "shop/orders.py")
            self.assertTrue(self.cli(*query))
            self.assertEqual(self.cli(*query), "")
            self.assertIn("Possible impact", self.cli(*query, "--full"))
            self.assertIn("totals", self.cli(*query, "--json"))
            with patch("baliza.memory._open", return_value=None):
                self.assertTrue(self.cli(*query))
        from argparse import Namespace
        from baliza.memory import delta
        for n in range(MAX_QUERIES + 1):
            delta(self.man, Namespace(session="s", cmd="explain", file=str(n),
                                      line=None, symbol=None), "apenas um exemplo")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM seen_context").fetchone()[0], MAX_QUERIES)

    def test_literal_in_another_parameter_never_selects_a_decision(self):
        self.put(self.suite, """\
            from shop import run
            # baliza: decisão Não estornar no relatório.
            def test_read(): run('read', 'refund')
            def test_refund(): run('refund', 'read')
            def test_keyword(): run(label='read', action='refund')
        """)
        args = ("explain", "shop/orders.py", "--symbol", "refund")
        for _ in range(2):
            result = self.cli(*args)
            self.assertIn("Conferir a reserva", result)
            self.assertNotIn("test_read", result)
            self.assertIn("test_refund", result)
            self.assertIn("test_keyword", result)

    def test_deferred_lookup_preserves_local_imports_and_invalidates_deleted_calls(self):
        self.put(self.suite, "def test_inside():\n    import shop\n    shop.run('refund', 'x')\n")
        args = ("explain", "shop/orders.py", "--symbol", "refund", "--json")
        first = self.cli(*args)
        self.assertEqual(first["references"][0]["symbol"], "test_inside")
        self.assertEqual(first, self.cli(*args))
        with local_cache(self.man, defer=True) as cache:
            index = collect(self.man, cache=cache)
            self.assertEqual(index.linked("test", {"shop.run"}), {self.suite})
            self.assertEqual(cache.misses, 0)
            self.assertIsNotNone(index["ledger/journal.py"].load)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM links WHERE path=?", (self.suite,))
        self.assertEqual(first, self.cli(*args))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE files SET facts='{}' WHERE path=?", (self.suite,))
        self.assertEqual(first, self.cli(*args))
        self.put(self.suite, "def test_inside(): pass\n")
        self.assertFalse(self.cli(*args)["references"])
        with local_cache(self.man, defer=True) as cache:
            index = collect(self.man, cache=cache)
            self.assertFalse(index.linked("test", {"shop.run"}))

    def test_new_cost_signal_is_not_masked_by_an_existing_one(self):
        path = "shop/sales.py"
        self.put(path, CONSUMER)
        event = {"session_id":"abc"}
        def edit():
            rows = self.cli("check", "--editing", "--json")["findings"]
            return describe(edit_changes(self.root, "ref", event, rows))
        with patch("baliza.__main__.scope", return_value=({path}, "ref")), \
                patch("baliza.rules.before", return_value=None):
            self.assertIn("refund", edit())
            self.assertFalse(edit())
            self.put(path, CONSUMER + "\ndef cancel(db, tenant, ident):\n"
                     "    return next((x for x in receipts(db,tenant) if x['id']==ident), None)\n")
            msg = edit()
            self.assertIn("cancel", msg)
            self.assertEqual(msg.count("consulta_excessiva"), 1)
            self.assertFalse(edit())
            self.assertIn("ticket_id", self.cli("check", "--performance", "--format", "text"))

    def test_absent_git_is_not_a_clean_comparison(self):
        data = self.cli("health", "--tests", "--changed", "--json")
        self.assertIsNone(data["revision"])
        self.assertIn("unavailable", data["note"])
        self.assertFalse(data["test_gaps"])
