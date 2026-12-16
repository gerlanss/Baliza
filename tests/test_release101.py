"""Regressão do fluxo completo. Produtos sintéticos em memória e chamadas por rota."""
from pathlib import Path
import tempfile
import unittest
import json
import sys
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr

from baliza.__main__ import main
from baliza.git_scope import git
from baliza import hook_runtime

APP = """class Handler:
    def __init__(self):
        self.product = None

    def route(self, path, body):
        p = self.product
        if path == 'products':
            self.product = {'id': 7, 'stock': body['stock']}
            return self.product.copy()
        if path == 'stock':
            delta = body['delta']
            if type(delta) is not int or not delta or p['stock'] + delta < 0:
                raise ValueError()
            p['stock'] += delta
        if path == 'sales':
            qty = body['qty']
            if p['stock'] < qty:
                raise ValueError()
            p['stock'] -= qty
        return p.copy()
"""
TEST = """import unittest
from shop import Handler

class Shop(unittest.TestCase):
    def setUp(self):
        self.shop = Handler()

    def req(self, path, body):
        try:
            return 200, getattr(self.shop, 'route')(path, body)
        except ValueError:
            return 400, {}

    def test_normal_purchase(self):
        p = self.req('products', {'stock': 5})[1]
        self.assertEqual(self.req('sales', {'product_id': p['id'], 'qty': 1})[0], 200)
"""
CASES = """
    def test_last_unit(self):
        p = self.req('products', {'stock': 1})[1]
        status, item = self.req('sales', {'product_id': p['id'], 'qty': 1})
        self.assertEqual(status, 200)
        self.assertEqual(item['stock'], 0)
        self.assertEqual(self.req('sales', {'product_id': p['id'], 'qty': 1})[0], 400)
        self.assertEqual(self.shop.product['stock'], 0)

    def test_adjustment_to_zero(self):
        p = self.req('products', {'stock': 2})[1]
        status, item = self.req('stock', {'product_id': p['id'], 'delta': -2})
        self.assertEqual(status, 200)
        self.assertEqual(item['stock'], 0)
        self.assertEqual(self.req('stock', {'product_id': p['id'], 'delta': -1})[0], 400)
        self.assertEqual(self.shop.product['stock'], 0)
"""


class Validation(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        (self.root/"shop.py").write_bytes(b"# service\n")
        git(self.root,"add","shop.py")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","base")
        self.ref=git(self.root,"rev-parse","HEAD").decode().strip()
        (self.root/"shop.py").write_bytes(APP.encode())
        (self.root/"tests").mkdir()
        self.file=self.root/"tests/test_shop.py"
        self.file.write_bytes(TEST.encode())

    def cli(self,*args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            actual=main(["--root",str(self.root),*args])
        self.assertEqual(actual,0,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue())

    def test_two_boundaries_one_hint_and_quiet_after_repair(self):
        def stop():
            return hook_runtime.event_result(self.root,self.ref,"Stop",
                dict(cwd=str(self.root),session_id="stock",hook_event_name="Stop"),portable=True)
        run=("--portable","test","--run","--",sys.executable,"-B","-m","unittest","discover","-s","tests")
        self.assertEqual(self.cli(*run)["tests"]["count"],1)
        self.assertEqual(self.cli("scenarios","--changed")["missing"],2)
        message=stop()["systemMessage"]
        self.assertLessEqual(len(message.encode()),300)
        self.assertEqual(message.count("lacuna_teste"),1)
        self.assertIn("saldo via ajuste",message)
        self.assertIn("última unidade",message)
        self.assertEqual(stop(),{})
        self.file.write_bytes((TEST+CASES).encode())
        self.assertEqual(self.cli(*run)["tests"]["count"],3)
        report=self.cli("scenarios","--changed")
        self.assertEqual(report["missing"],0)
        self.assertEqual([g["scenarios"][0]["status"] for g in report["groups"]],["observed","observed"])
        self.assertEqual(stop(),{})

    def test_mutations_prove_change_in_test_sensitivity(self):
        for suite,expected in ((TEST,"survived"),(TEST+CASES,"killed")):
            self.file.write_bytes(suite.encode())
            plan=self.cli("mutate","--limit","2","--run")
            self.assertEqual(plan["control"],"passed")
            self.assertEqual({c.get("route") for c in plan["candidates"]},{"stock","sales"},plan)
            self.assertEqual([c["result"] for c in plan["candidates"]],[expected]*2)
        self.assertEqual((self.root/"shop.py").read_bytes(),APP.encode())

    def test_calculated_guard_is_delivered_once_and_retires_after_repair(self):
        variant = APP.replace("if type(delta) is not int or not delta or p['stock'] + delta < 0:",
                              "units = delta + p['stock']\n            if 500 < units or 0 > units:")
        (self.root/"shop.py").write_bytes(variant.encode())
        run=("--portable","test","--run","--",sys.executable,"-B","-m","unittest","discover","-s","tests")
        def stop():
            return hook_runtime.event_result(self.root, self.ref, "Stop",
                dict(cwd=str(self.root), session_id="units", hook_event_name="Stop"), portable=True)
        self.file.write_bytes((TEST + CASES.split("    def test_adjustment_to_zero")[0]).encode())
        self.assertEqual(self.cli(*run)["tests"]["count"], 2)
        note = stop()["systemMessage"]
        self.assertEqual(note.count("lacuna_teste"), 1)
        self.assertIn("zerar saldo via ajuste", note)
        self.assertNotIn("última unidade", note)
        self.assertEqual(stop(), {})
        self.file.write_bytes((TEST + CASES).encode())
        self.assertEqual(self.cli(*run)["tests"]["count"], 3)
        self.assertEqual(self.cli("scenarios", "--changed")["missing"], 0)
        self.assertEqual(stop(), {})

    def test_density_metrics_are_not_duplicates(self):
        (self.root/"ui.css").write_text(".row{padding:0;}"*100,encoding="utf8")
        data=self.cli("debt")["metrics"]
        self.assertEqual(data["dense"]["opened"],1)
        self.assertEqual(data["duplicates"]["opened"],0)
        (self.root/"shop.py").write_text("def process(n):\n"+"".join(
            f"    if n == {i}:\n        return {i}\n" for i in range(40)),encoding="utf8")
        result=self.cli("--portable","check","--editing")
        self.assertEqual([r["rule"] for r in result["findings"]],["complexidade"])
