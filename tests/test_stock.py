"""Fixtures HTTP sintéticas. Nenhuma rota ou suíte da amostra é executada."""
import json
from pathlib import Path
from textwrap import dedent, indent
import unittest
from unittest.mock import patch

from baliza.advice import validation
from baliza.portable import Project
from baliza.stock import audit


SOURCE = """\
def route(product, p, delta, qty):
    if product["stock"] + delta < 0: raise Bad()
    if p["stock"] < qty: raise Bad()
"""
SETUP = "p = self.req('products', {'stock': 1, 'branch_id': 4})[1]\n"
SALE = "self.req('sales', {'product_id': p['id'], 'qty': 1})"
ADJUST = "self.req('stock', {'product_id': p['id'], 'delta': -1})"
TEST = "tests/test_app.py"
TEMPORARY = """def route(path, product, delta):
    if path == 'stock':
        stock = product['stock'] + delta
        if not 0 <= stock <= 1_000_000_000: raise Bad()
"""


def snapshot(code, source, skipped=()):
    files = {"app.py": source, TEST: "class App:\n    def test_api(self):\n" + indent(dedent(code), "        ")}
    project = Project(Path.cwd(), persist=False, snapshot=(files, skipped))
    project.records = json.loads(json.dumps(project.records))
    return project


def rows(code, *, source=SOURCE, paths=None, skipped=()):
    project = snapshot(code, source, skipped)
    with patch("baliza.stock.facts", side_effect=AssertionError("fatos já indexados")):
        return audit(project, paths)


def states(*args, **kwargs):
    return [r["scenarios"][0]["status"] for r in rows(*args, **kwargs)]


class Stock(unittest.TestCase):
    def test_other_requests_and_an_ordinary_sale_are_not_boundary_examples(self):
        unrelated = "self.req('customers', {'name':'example'})"
        a, b = rows(unrelated)
        self.assertNotEqual(a["key"], b["key"])
        self.assertEqual([a["line"], b["line"]], [2, 3])
        self.assertEqual([r["scenarios"][0]["name"] for r in (a, b)],
                         ["zerar saldo via ajuste", "vender a última unidade"])
        self.assertTrue(all(r["gaps"] == 1 and r["confidence"] == "high" for r in (a, b)))
        self.assertEqual(rows(unrelated, source="\n"+SOURCE)[0]["key"], a["key"])
        self.assertEqual(rows(unrelated, paths=[TEST]), [a, b])
        self.assertEqual(rows(unrelated, paths=["unrelated.py"]), [])
        normal = SETUP.replace("'stock': 1", "'stock': 3") + f"self.assertEqual({SALE}[0], 201)"
        self.assertEqual(states(normal), ["missing", "missing"])
        self.assertEqual(rows("self.assertEqual(1-1, 0)"), [])

    def test_success_linked_to_the_same_request_and_zero_balance(self):
        adjust = SETUP + f"status, data = {ADJUST}\nself.assertEqual(data['stock'], 0)"
        sale = SETUP + f"answer = {SALE}\nassert answer[0] == 201"
        self.assertEqual(states(adjust), ["observed", "missing"])
        self.assertEqual(states(sale), ["missing", "observed"])
        self.assertEqual(rows(sale)[1]["scenarios"][0]["tests"], [{"path": TEST, "line": 4}])
        self.assertEqual(states(SETUP + f"self.assertEqual(200, {ADJUST}[0])"), ["observed", "missing"])

    def test_dynamic_and_cross_product(self):
        def sale(qty):
            call = SALE.replace("'qty': 1", "'qty': " + qty)
            return SETUP + f"self.assertEqual({call}[0], 201)"
        self.assertEqual(states(sale("p['stock']")), ["missing", "observed"])
        self.assertEqual(states(sale("quantity()")), ["missing", "unknown"])
        self.assertEqual(states(SETUP.replace("p =", "q =") + sale("q['stock']")), ["missing", "missing"])
        self.assertEqual(states(SETUP + SALE + "\nself.assertEqual(1,1)"), ["missing", "unknown"])
        stale = SETUP + f"self.assertEqual({ADJUST}[0], 200)\nself.assertEqual({SALE}[0], 201)"
        self.assertEqual(states(stale), ["observed", "unknown"])
        call = ADJUST.replace("-1", "-p['stock']")
        self.assertEqual(states(SETUP + f"self.assertEqual({call}[0],200)"), ["observed","missing"])

    def test_get_invalid_quantity_wrong_account_and_rejection(self):
        for call, code in ((SALE[:-1] + ", method='GET')", 200),
                           (SALE.replace("'qty': 1", "'qty': 0"), 200),
                           (SALE.replace("'qty': 1", "'qty': -1"), 200),
                           (SALE.replace("'qty': 1", "'qty': True"), 200),
                           (SALE.replace("'qty': 1", "'qty': 1, 'branch_id': 5"), 201),
                           (ADJUST.replace("-1", "1"), 201), (SALE, 409), (ADJUST, 400)):
            self.assertEqual(states(SETUP + f"self.assertEqual({call}[0], {code})"), ["missing", "missing"])

    def test_strict_predicate_and_partial_suite(self):
        self.assertFalse(rows(SETUP, source=SOURCE.replace("<", "<=")))
        self.assertFalse(rows(SETUP, source=SOURCE.replace("stock", "price")))
        self.assertFalse(rows(SETUP, source=SOURCE.replace("raise Bad()", "return 1")))
        self.assertEqual(states(SETUP, skipped=["tests/test_other.py"]), ["unknown", "unknown"])
        pt = SOURCE.replace("stock", "estoque").replace("qty", "quantidade").replace("delta", "ajuste")
        self.assertEqual(states(SETUP, source=pt), ["missing", "missing"])

    def test_compound_guard_get_without_known_stock_and_another_transfer(self):
        source = SOURCE.replace('if product', 'if type(delta) is not int or not delta or product')
        source += """
def transfer(p, qty):
    if p['stock'] < qty: raise Bad()
"""
        get = "p = self.req('products')[1][0]\n"
        self.assertEqual(states(get + SALE, source=source), ["missing", "unknown"])
        self.assertEqual(states(get + f"self.assertEqual({SALE}[0], 201)", source=source), ["missing", "unknown"])
        sale = SALE.replace("'qty': 1", "'qty': p['stock']")
        self.assertEqual(states(get + f"self.assertEqual({sale}[0], 201)", source=source), ["missing", "observed"])
        self.assertEqual(states(SETUP + f"self.assertEqual({ADJUST}[0], 200)", source=source), ["observed", "missing"])

    def test_restock_invalidates_original_balance_only_for_that_product(self):
        increase = ADJUST.replace("-1", "1")
        sale = f"assert {SALE}[0] == 200"
        for first in (increase, f"assert {increase}[0] == 200", f"assert {increase}[1]['stock'] == 2",
                      f"assert {increase}[0] == 200\nassert {ADJUST}[0] == 400"):
            with self.subTest(first=first):
                self.assertEqual(states(SETUP + first + "\n" + sale), ["missing", "unknown"])
        refused = SETUP + f"assert {increase}[0] == 400\n" + sale
        self.assertEqual(states(refused), ["missing", "observed"])
        other = SETUP + SETUP.replace("p =", "q =") + increase.replace("p[", "q[") + "\n" + sale
        self.assertEqual(states(other), ["missing", "observed"])

    def test_transfer_dispatch_with_multiple_conditions_keeps_sale_rule(self):
        for condition in ("path == 'transfer' and method == 'POST'",
                          "method == 'POST' and path == '/api/transfer/'"):
            source = f"""def route(path, method, product, qty):
    if {condition}:
        if product['stock'] < qty: raise Bad()
    elif path == 'sales':
        if product['stock'] < qty: raise Bad()
"""
            with self.subTest(condition=condition):
                self.assertEqual([row["line"] for row in rows(SETUP, source=source)], [5])
                self.assertEqual(states(SETUP + f"assert {SALE}[0] == 200", source=source), ["observed"])
        shared = source.replace(condition, "path == 'transfer' or path == 'sales'")
        self.assertEqual(rows(SETUP, source=shared), [])
        payment = """def route(path, payment, product, qty):
    if path == 'sales' and payment == 'transfer':
        if product['stock'] < qty: raise Bad()
"""
        self.assertEqual(states(SETUP, source=payment), ["missing"])

    def test_subtest_preserves_linear_bindings_and_reference_lines(self):
        code = SETUP + f"""with self.subTest(case="last"):
    status, data = {SALE}
    self.assertEqual(status, 201)
"""
        self.assertEqual(states(code), ["missing", "observed"])
        self.assertEqual(rows(code)[1]["scenarios"][0]["tests"], [{"path": TEST, "line": 5}])
        self.assertEqual(states(code.replace("201", "409")), ["missing", "missing"])
        self.assertEqual(states(code.replace("self.assertEqual(status, 201)", "pass")), ["missing", "unknown"])
        adjust = "with self.subTest():\n" + indent(SETUP + f"assert {ADJUST}[0] == 200", "    ")
        self.assertEqual(states(adjust), ["observed", "missing"])

    def test_adjacent_adjustment_and_strict_zero_guard(self):
        source = TEMPORARY
        guard = "not 0 <= stock <= 1_000_000_000"
        for test in (guard, "stock < 0"):
            code = source.replace(guard, test)
            with self.subTest(test=test):
                row, = rows(SETUP, source=code)
                self.assertEqual((row["line"], row["gaps"]), (4, 1))
                self.assertEqual(row["scenarios"][0]["name"], "zerar saldo via ajuste")
                self.assertEqual(states(SETUP + f"assert {ADJUST}[0] == 200", source=code), ["observed"])
        for test in ("0 <= stock <= 100", "not 0 < stock <= 100", "not 0 <= stock <= -1",
                     "not 0 <= other <= 100", "stock <= 0", "stock < 1", "other < 0"):
            with self.subTest(test=test):
                self.assertEqual(rows(SETUP, source=source.replace(guard, test)), [])
        for replacement in ("product['price'] + delta", "product['stock'] - delta",
                            "product['stock'] + fee", "product['stock'] + delta\n        stock = 2",
                            "product['stock'] + delta\n    else:"):
            with self.subTest(replacement=replacement):
                self.assertEqual(rows(SETUP, source=source.replace("product['stock'] + delta", replacement)), [])

    def test_rejections_zero_delta_and_restock_leave_a_new_gap(self):
        code = """\
product = self.ok(self.client.post('/products', {'stock': 5}))
self.assertEqual(self.client.post('/stock', {'product_id': product['id'], 'delta': -100000})[0], 409)
self.assertEqual(self.client.post('/stock', {'product_id': product['id'], 'delta': 0})[0], 400)
self.ok(self.client.post('/stock', {'product_id': product['id'], 'delta': 3}))
"""
        prior = snapshot("pass", "# base\n")
        with patch("baliza.review.baseline", return_value=([], prior)):
            project = snapshot(code, TEMPORARY)
            row, = validation(project, {"app.py", TEST}, "HEAD")
            self.assertEqual((row["rule"], row["line"]), ("lacuna_teste", 4))
            self.assertIn("zerar saldo via ajuste", row["note"])
            for delta in ("-5", "compute_delta()"):
                with self.subTest(delta=delta):
                    uncertain = code.replace("'delta': 3", "'delta': " + delta)
                    self.assertEqual(states(uncertain, source=TEMPORARY), ["unknown"])
                    self.assertEqual(validation(snapshot(uncertain, TEMPORARY), {"app.py", TEST}, "HEAD"), [])

    def test_ok_name_alone_does_not_prove_success(self):
        product = "p = self.client.post('/products', {'stock': 3})[1]\n"
        adjust = "self.client.post('/stock', {'product_id': p['id'], 'delta': -3})"
        for check, expected in ((f"self.ok({adjust})", "unknown"),
                                (f"self.assertEqual({adjust}[0], 409)", "missing"),
                                (f"self.assertEqual({adjust}[0], 200)", "observed")):
            with self.subTest(check=check):
                self.assertEqual(states(product + check, source=TEMPORARY), [expected])
