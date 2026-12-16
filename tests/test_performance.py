"""Estimated cost points to static references and never measures or executes SQL."""
import ast
import json
from textwrap import dedent
import unittest

from baliza.performance import analyze, facts
from baliza.symbols import imports


PROVIDER = """\
def fetch(db, tenant, ticket_id=None):
    sql = 'SELECT * FROM payments WHERE tenant=?'
    args = [tenant]
    if ticket_id is not None:
        sql += ' AND ticket_id=?'
        args.append(ticket_id)
    return [dict(row) for row in db.execute(sql + ' ORDER BY id', args)]
"""

CONSUMER = """\
import ledger as account

def receipts(db, tenant):
    events = account.list_payments(db, tenant)
    amounts = {}
    for event in events:
        ticket = event['ticket_id']
        amounts[ticket] = event['value']
    result = []
    for ticket, total in amounts.items():
        row = db.execute("SELECT branch FROM receipts WHERE id=?", (ticket,)).fetchone()
        result.append(dict(id=ticket, branch=row[0], total=total))
    return sorted(result, key=lambda item: item['total'])

def refund(db, tenant, ident):
    return next((x for x in receipts(db, tenant) if x["id"] == ident), None)
"""


def record(path, code):
    tree = ast.parse(dedent(code))
    return dict(cost=json.loads(json.dumps(facts(tree, path))), bindings=imports(tree, path))


class Performance(unittest.TestCase):
    path = "shop/sales.py"

    def report(self, code, before=None, provider=PROVIDER):
        index = {"ledger/__init__.py": record("ledger/__init__.py", "from .journal import fetch as list_payments"),
                 "ledger/journal.py": record("ledger/journal.py", provider),
                 self.path: record(self.path, code)}
        previous = None if before is None else {self.path: record(self.path, before)}
        return analyze(None, index, previous=previous)

    def test_single_history_lookup_has_targeted_public_reference(self):
        item, loop = self.report(CONSUMER, "")
        self.assertEqual((item["kind"], item["symbol"], item["line"]), ("single_lookup", "refund", 16))
        self.assertEqual(item["confidence"], "high")
        self.assertIn("ledger.list_payments", item["note"])
        self.assertIn("ticket_id", item["note"])
        self.assertIn("ledger/journal.py:1", item["note"])
        self.assertEqual((loop["kind"],loop["line"],loop["confidence"]), ("query_in_loop", 11, "candidate"))

    def test_filtered_lookup_keeps_listing_diagnostic_on_demand(self):
        improved = CONSUMER.split("def refund")[0] + """
def refund(db, tenant, ident):
    return account.list_payments(db, tenant, ident)
"""
        self.assertEqual([r["kind"] for r in self.report(improved)], ["query_in_loop"])
        self.assertEqual(self.report(improved, CONSUMER), [])

    def test_only_new_or_additional_queries(self):
        self.assertEqual(self.report("\n# moved\n" + CONSUMER, CONSUMER), [])
        more = CONSUMER.replace("        result.append", """        db.execute("SELECT city FROM accounts WHERE id=?", (ticket,))
        result.append""")
        self.assertEqual([r["kind"] for r in self.report(more, CONSUMER)], ["query_in_loop"])

    def test_direct_from_alias_and_already_bound_filters(self):
        def filtered(args):
            return f"""
                from ledger import list_payments as find_all
                def refund(db, tenant, ident):
                    items = find_all({args})
                    for item in items:
                        if ident == item.ticket_id:
                            return item
            """
        self.assertEqual(self.report(filtered("db, tenant"))[0]["confidence"], "high")
        for args in ("db, tenant, ident", "db, tenant, ticket_id=ident", "db, *args", "db, **kwargs"):
            self.assertFalse(self.report(filtered(args)))

    def test_no_inference_from_similar_name_or_optional_param_alone(self):
        plain = "def fetch(db, tenant, ticket_id=None): return db.execute('SELECT * FROM payments').fetchall()"
        self.assertFalse(any(r["confidence"] == "high" for r in self.report(CONSUMER, provider=plain)))
        self.assertFalse(self.report("""
            def receipts(db):
                return []
            def pick(db, ident):
                return next((x for x in receipts(db) if x["ticket_id"] == ident), None)
        """))

    def test_shadowed_binding_and_unbound_filter_never_prompt(self):
        shadow = CONSUMER.replace("def receipts(db, tenant):", "def receipts(db, tenant, account):")
        unbound = PROVIDER.replace("args.append(ticket_id)", "args.append(tenant)")
        for rows in (self.report(shadow), self.report(CONSUMER, provider=unbound)):
            self.assertFalse(any(r["confidence"] == "high" for r in rows))

    def test_direct_materialization_requires_single_record_evidence(self):
        source = """
            def get(db, ident):
                items = db.execute("SELECT id FROM orders").fetchall()
                return next((x for x in items if x['id'] == ident), None)
        """
        item, = self.report(source)
        self.assertEqual((item["kind"], item["confidence"]), ("single_lookup", "candidate"))
        self.assertFalse(self.report(source.replace(".fetchall()", "")))
        self.assertFalse(self.report(source.replace("== ident", "== x['parent_id']")))

    def test_nested_loop_improvements_are_silent(self):
        more = """
            def find(db, groups):
                for group in groups:
                    for ident in group:
                        db.execute("select cost from orders where id=?", (ident,))
        """
        less = """
            def find(db, ids):
                for ident in ids:
                    db.execute("select cost from orders where id=?", (ident,))
        """
        self.assertFalse(self.report(less, more))
        self.assertEqual(self.report(more, less)[0]["depth"], 2)

    def test_comprehension_source_runs_once_its_body_can_repeat(self):
        rows = self.report("""
            def pairs(db):
                return [db.execute("select amount from bills where id=?", (item.id,)).fetchone()
                        for item in db.execute("select id from items")]

            def get(db):
                for row in db.execute("SELECT id FROM items"):
                    print(row)
        """)
        self.assertEqual([(r["line"],r["kind"]) for r in rows], [(3,"query_in_loop")])

    def test_module_and_nested_functions_are_separate(self):
        rows = self.report("""
            for order in orders:
                db.execute("SELECT id FROM items WHERE order_id=?", (order.id,))
            def create_worker():
                def next_batch(db):
                    while db.execute("SELECT id FROM jobs").fetchone():
                        handle_one(db)
                return next_batch
        """)
        self.assertEqual([r["symbol"] for r in rows], ["<module>", "create_worker.next_batch"])

    def test_transaction_only_same_receiver_and_arguments(self):
        rows = self.report("""
            def run(db, ident):
                db.execute('BEGIN IMMEDIATE')
                first = db.execute('SELECT * FROM orders WHERE id=?', (ident,)).fetchone()
                other = db.execute('SELECT * FROM orders WHERE id=?', (42,)).fetchone()
                again = db.execute('SELECT * FROM orders WHERE id=?', (ident,)).fetchone()
                db.commit()
                return db.execute('SELECT * FROM orders WHERE id=?', (ident,)).fetchone()

            def update(db):
                with db:
                    db.execute('SELECT * FROM fees')
                    db.execute('UPDATE fees SET active=1')
                    db.execute('SELECT * FROM fees')

            def movement(db, ident):
                with db:
                    db.execute('SELECT * FROM products WHERE id=?', (ident,))
                    ident = 456
                    db.execute('SELECT * FROM products WHERE id=?', (ident,))
        """)
        self.assertEqual([(r["kind"], r["line"], r["confidence"]) for r in rows],
                         [("repeated_query", 6, "candidate")])

    def test_ignores_tests_unreadable_baselines_and_deleted_sources(self):
        item = record(self.path, CONSUMER)
        self.assertFalse(analyze(None, {self.path: dict(item, is_test=True)}))
        self.assertFalse(analyze(None, {self.path: item}, previous={self.path: dict(error="SyntaxError")}))
        self.assertFalse(analyze(None, {}, previous={self.path: item}))
        self.assertEqual(len(analyze(None, {self.path: item}, previous={self.path: None})), 2)

    def test_metadata_does_not_contain_queries_business_values_or_bodies(self):
        item = record(self.path, """
            raise AssertionError("no execution")
            def lookup(db, keys):
                for key in keys:
                    db.execute("SELECT id FROM secret_table WHERE token = ?", ("client-secret",))
        """)
        self.assertTrue(item["cost"])
        for token in ("secret_table", "SELECT", "client-secret", "no execution"):
            self.assertNotIn(token, json.dumps(item))
