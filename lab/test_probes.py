"""Inspect synthetic mutation candidates without running any source or HTTP checks."""
from pathlib import Path
import unittest

from lab import probes


def sites(source):
    return list(probes.find_sites({Path("any/path.py"): source.encode()}))


class MutationSites(unittest.TestCase):
    def test_adjacent_balance_uses_expression_in_either_order(self):
        for expr in ("product['stock'] + delta", "delta + item.stock", "stock + payload['delta']"):
            for name in ("new", "remaining", "stock", "updated", "new_stock"):
                with self.subTest(name=name, expr=expr):
                    src = f"{name} = {expr}\nif {name}<0 or {name}>MAX_INT: fail()\n"
                    site, = sites(src)
                    self.assertEqual(site, ("Stock adjustment to zero", Path("any/path.py"), 2,
                                            src.replace("<0", "<=0").encode(), probes.exact_zero, "< to <="))

    def test_inline_reversed_and_chained(self):
        for src, before, after in [
            ("if delta + item['stock'] < 0: reject()", "<", "<="),
            ("if not 0 <= item['stock'] + delta <= 100: reject()", "<=", "<"),
            ("total: int = row.stock + delta\nif not 0 <= total <= MAX: reject()", "<=", "<"),
            ("left = delta + row['stock']\nif left > MAX or 0 > left: reject()", "0 >", "0 >="),
        ]:
            with self.subTest(src=src):
                site, = sites(src)
                self.assertEqual(site[3], src.replace(before, after, 1).encode())
                self.assertIs(site[4], probes.exact_zero)

    def test_skip_unrelated_and_ambiguous_balances(self):
        for src in [
            "if stock < 0: reject()",
            "new_stock = p['stock'] + delta\nif updated < 0: reject()",
            "stock = p['stock'] - delta\nif stock < 0: reject()",
            "stock = p['price'] + delta\nif stock < 0: reject()",
            "stock = p['stock'] + delta\nstock = other\nif stock < 0: reject()",
            "if ready:\n    stock = p['stock'] + delta\nif stock < 0: reject()",
            "stock = p['stock'] + delta\nif (stock := other) or stock < 0: reject()",
            "delta = 3\nif not 0 <= stock <= 100: reject()",
        ]:
            with self.subTest(src=src):
                self.assertEqual(sites(src), [])

    def test_independent_sale_and_booking_mutations(self):
        src = "if qty > product['stock']: reject()\nif start < other_end: reject()"
        sale, booking = sites(src)
        self.assertEqual(sale[3:5], (src.replace(">", ">=").encode(), probes.last_sale))
        self.assertEqual(booking[3:5], (src.replace("<", "<=").encode(), probes.accept.adjacent))
