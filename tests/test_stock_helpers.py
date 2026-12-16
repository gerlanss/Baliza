"""Regras de estoque por AST. Nenhuma função das amostras é executada."""
from pathlib import Path
from textwrap import indent
import unittest
from unittest.mock import patch

from baliza import advice, stock
from baliza.portable import Project


HELPER = '''def reject(message, status=400):
    """Abort the transaction."""
    raise APIError(status, message)
'''
ROUTE = '''def submit(product, delta, qty):
    if delta == 0 or product["stock"] + delta < 0 or product["stock"] + delta > 1000:
        reject("Invalid balance")
    if product["stock"] < qty:
        reject("Out of stock", status=409)
'''
SERVICE = '''{"client_id": client, "branch_id": branch, "service": "Grooming",
           "price": 2500, "qty": 2, "method": "cash"}'''
ORDINARY = '''product = c.post("products", {"stock": 3})[1]
sale = c.post("sales", {"product_id": product["id"], "qty": 2})[1]
assert c.get("products")[1][0]["stock"] == 1
assert c.post("sales", {"product_id": product["id"], "qty": 2})[0] == 400
'''
EXACT = '''p = c.post("products", {"stock": 2})[1]
assert c.post("stock", {"product_id": p["id"], "delta": -2})[1]["stock"] == 0
q = c.post("products", {"stock": 1})[1]
assert c.post("sales", {"product_id": q["id"], "qty": 1})[0] == 201
'''
BALANCE = '''def fail(message):
    raise ValueError(message)

def adjust(product, delta):
    {name} = product["stock"] + delta
    if {guard}:
        fail("Invalid balance")
'''


def project(code, source=HELPER + ROUTE):
    files = {"pkg/api.py": source, "tests/test_api.py": "def test_flow():\n" + indent(code, "    ")}
    return Project(Path.cwd(), persist=False, snapshot=(files, []))


def statuses(code):
    return [r["scenarios"][0]["status"] for r in stock.audit(project(code))]


class StockHelpers(unittest.TestCase):
    def test_adjacent_balance_with_separate_overflow_guard(self):
        for name in ("stock", "new_stock"):
            upper = f"{name} > 9223372036854775807"
            for lower in (f"{name} < 0", f"0 > {name}"):
                for guard in (f"{lower} or {upper}", f"{upper} or {lower}"):
                    with self.subTest(guard=guard):
                        source = BALANCE.format(name=name, guard=guard)
                        rows = stock.audit(project(ORDINARY, source))
                        self.assertEqual([(r["line"], r["confidence"], r["gaps"]) for r in rows],
                                         [(6, "high", 1)])
                        self.assertEqual(rows[0]["scenarios"][0]["name"], "zerar saldo via ajuste")

    def test_balance_hint_disappears_after_success_at_zero(self):
        source = BALANCE.format(name="stock", guard="stock < 0 or stock > 9223372036854775807")
        # Vender a última unidade não cobre o ajuste que deixa saldo zero.
        sale_only = project('p = c.post("products", {"stock": 2})[1]\n'
                            'assert c.post("sales", {"product_id": p["id"], "qty": 2})[0] == 201', source)
        adjusted = project(EXACT, source)
        with patch("baliza.review.baseline", return_value=([], None)):
            notices = advice.validation(sale_only, set(sale_only.files), "HEAD")
            self.assertEqual([(n["rule"], n["line"]) for n in notices], [("lacuna_teste", 6)])
            self.assertIn("zerar saldo via ajuste", notices[0]["note"])
            self.assertNotIn("última unidade", notices[0]["note"])
            self.assertEqual(advice.validation(adjusted, set(adjusted.files), "HEAD"), [])
        observed, = stock.audit(adjusted)
        self.assertEqual(observed["scenarios"][0]["status"], "observed")

    def test_ambiguous_balance_guards_stay_quiet(self):
        for guard in ("new_stock < 0 and new_stock > 100",
                      "other < 0 or new_stock > 100", "new_stock > 100 or 0 > other",
                      "new_stock <= 0 or new_stock > 100", "0 >= new_stock or new_stock > 100",
                      "check() or new_stock < 0", "new_stock < 0 or new_stock > limit()",
                      "(new_stock := other) > 100 or new_stock < 0",
                      "new_stock < 0 or (new_stock := other) > 100"):
            with self.subTest(guard=guard):
                source = BALANCE.format(name="new_stock", guard=guard)
                self.assertEqual(stock.audit(project(ORDINARY, source)), [])

    def test_non_adjacent_or_replaced_balance_stays_quiet(self):
        source = BALANCE.format(name="new_stock", guard="0 > new_stock or new_stock > 100")
        for extra in ("other = 1", "new_stock = other", "new_stock += 1", "check()"):
            with self.subTest(extra=extra):
                changed = source.replace("    if ", f"    {extra}\n    if ")
                self.assertEqual(stock.audit(project(ORDINARY, changed)), [])

    def test_both_limits_one_note_then_quiet(self):
        service = f"data = {SERVICE}\nstatus, sale = c.post('sales', data)\nassert status == 201\n"
        before = project(ORDINARY + service)
        rows = stock.audit(before)
        self.assertEqual([(r["line"], r["confidence"], r["gaps"]) for r in rows],
                         [(5, "high", 1), (7, "high", 1)])
        with patch("baliza.review.baseline", return_value=([], None)):
            note, = advice.validation(before, set(before.files), "HEAD")
            self.assertEqual(note["rule"], "lacuna_teste")
            self.assertIn("zerar saldo via ajuste", note["note"])
            self.assertIn("última unidade", note["note"])
            after = project(ORDINARY + service + EXACT)
            self.assertEqual(advice.validation(after, set(after.files), "HEAD"), [])
        self.assertEqual(statuses(EXACT), ["observed", "observed"])
        with patch("baliza.review.baseline", return_value=([], before)):
            self.assertEqual(advice.validation(before, set(before.files), "HEAD"), [])

    def test_simple_service_payloads_do_not_mask_stock_sales(self):
        for code in [f"c.post('sales', {SERVICE})", f"body = {SERVICE}\nc.post('/api/sales', json=body)",
                     f"body = {SERVICE}\nself.request('POST', '/sales', body)"]:
            with self.subTest(code=code):
                self.assertEqual(statuses(code), ["missing", "missing"])

    def test_ambiguous_payloads_remain_unknown(self):
        for body in ["{'service': tag}", "{'service': 'A', 'product_id': key}",
                     "{'service': 'A', **other}", "{'service': 'A', key: value}",
                     "{'service': 'A', 'items': items}", "{'service': 'A', 'service': 'B'}",
                     "factory()", "{'service': 'A'}\nbody.update(other)", "{'service': 'A'}\nbody = other"]:
            with self.subTest(body=body):
                self.assertEqual(statuses(f"body = {body}\nc.post('sales', body)"), ["missing", "unknown"])
        for extra in ["**options", "json=other", "product_id=sku", "headers=change(body)"]:
            with self.subTest(extra=extra):
                code = f"body = {SERVICE}\nc.post('sales', body, {extra})"
                self.assertEqual(statuses(code), ["missing", "unknown"])

    def test_ambiguous_helpers_do_not_trigger(self):
        for variant in ["@wrapper\n" + HELPER, "async " + HELPER, HELPER + HELPER,
                        HELPER.replace("raise APIError", "return APIError"),
                        HELPER.replace("raise APIError", "if message: raise APIError"),
                        HELPER.replace("raise APIError(status, message)", "raise (yield message)"),
                        HELPER + "reject = other\n", HELPER + "from pkg import reject\n",
                        HELPER + "import helper as reject\n", HELPER + "from other import *\n",
                        HELPER + "globals()['reject'] = helper\n", HELPER + "del reject\n",
                        HELPER + "reject.__code__ = other.__code__\n", HELPER + "class reject: pass\n"]:
            with self.subTest(variant=variant):
                self.assertEqual(stock.facts("api.py", variant + ROUTE), {})

    def test_call_must_refer_unambiguously_to_the_helper(self):
        for variant in [ROUTE.replace("delta, qty", "delta, qty, reject"),
                        ROUTE.replace("    if delta", "    reject = other\n    if delta"),
                        ROUTE.replace("    if delta", "    def reject(*a): pass\n    if delta"),
                        ROUTE.replace("    if delta", "    import other as reject\n    if delta"),
                        ROUTE.replace("    if delta", "    try: pass\n    except Exception as reject: pass\n    if delta"),
                        ROUTE.replace("reject(", "self.reject("), ROUTE.replace("reject(", "reject(*args, "),
                        ROUTE.replace("reject(", "reject(**kw, message=")]:
            with self.subTest(variant=variant):
                self.assertEqual(stock.facts("api.py", HELPER + variant), {})

    def test_existing_guards_and_transfer_exclusion(self):
        route = ROUTE.replace("reject(", "return reject(")
        self.assertEqual(len(stock.facts("api.py", route + HELPER)["rules"]), 2)
        self.assertEqual(stock.facts("api.py", HELPER + route.replace("submit", "transfer")), {})
        self.assertEqual(stock.facts("api.py", HELPER + route.replace("<", "<=")), {})
