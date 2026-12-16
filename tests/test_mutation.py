"""O controle precisa passar antes de qualquer mutação. Só os testes relacionados executam."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from baliza.__main__ import main
from baliza.git_scope import git

SOURCE = """def allowed(amount):
    return amount > 10
"""
SUITE = """import unittest
from price import allowed
class Value(unittest.TestCase):
    def test_limit(self):
        self.assertTrue(allowed(11))
"""

API = """class Bad(Exception):
    pass

class Handler:
    def handle_api(self, method):
        path, d = self.path, self.payload
        if path == 'products':
            if d['price'] < 0: raise Bad('price')
        elif path == 'stock' and method == 'POST':
            p, delta = {'stock': 8}, d['delta']
            if type(delta) is not int or not delta or p['stock'] + delta < 0: raise Bad('stock')
        elif path == 'sales':
            if 'product_id' in d:
                product, qty = {'stock': 8}, d['qty']
                if product['stock'] < qty: raise Bad('sales')
        return 200
"""

HTTP = """import unittest
import api

class Checkout(unittest.TestCase):
    def req(self, path, payload):
        h = api.Handler()
        h.path, h.payload = path.removeprefix('/api/'), payload
        try:
            return getattr(h, 'handle_api')('POST')
        except api.Bad:
            return 409

    post = req

    def test_checkout(self):
        self.assertEqual(self.req('products', {'price': 2}), 200)
        self.assertEqual(self.req('/api/sales', {'product_id': 1, 'qty': 3}), 200)
"""
BOUNDARIES = """        self.assertEqual(self.post('/api/stock', {'delta': -8}), 200)
        self.assertEqual(self.req('sales', {'product_id': 1, 'qty': 8}), 200)
"""


class Mutation(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        self.put("price.py","def allowed(amount):\n    return True\n")
        self.put("unrelated.py","def other(amount):\n    return amount >= 12\n")
        self.put("test_bad.py","raise AssertionError('não executar')\n")
        git(self.root,"add",".")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","base")
        self.put("price.py",SOURCE)
        self.put("test_price.py",SUITE)

    def put(self,path,source):
        file=self.root/path
        file.parent.mkdir(exist_ok=True,parents=True)
        file.write_bytes(source.encode())

    def cli(self,*args,code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            rc=main(["--root",str(self.root),"mutate",*args])
        self.assertEqual(rc,code,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_preview_only_changed_comparisons_and_targeted_tests(self):
        with patch("baliza.mutation._run_one",side_effect=AssertionError):
            plan=self.cli()
        self.assertEqual(plan["status"],"preview")
        row,=plan["candidates"]
        self.assertEqual((row["path"],row["name"],row["tests"]),("price.py","allowed",["test_price.py"]))
        self.assertEqual(self.cli("--symbol","other")["candidates"],[])
        self.assertFalse((self.root/".baliza").exists())
        self.cli("--limit","21",code=2)

    def test_mutant_survives_until_boundary_is_tested(self):
        result=self.cli("--run")
        self.assertEqual(result["control"],"passed")
        self.assertEqual(result["candidates"][0]["result"],"survived")
        self.put("test_price.py",SUITE+"        self.assertFalse(allowed(10))\n")
        changed=self.cli("--run")
        self.assertEqual(changed["candidates"][0]["result"],"killed")
        self.assertEqual((self.root/"price.py").read_bytes(),SOURCE.encode())
        self.assertFalse((self.root/".baliza").exists())

    def test_http_fallback_survives_until_both_exact_boundaries_are_checked(self):
        self.put("api.py", API)
        self.put("tests/test_app.py", HTTP)
        result = self.cli("--run", "--limit", "2")
        self.assertEqual(result["control"], "passed")
        rows = result["candidates"]
        self.assertEqual([(r["route"], r["association"], r["result"]) for r in rows],
                         [("stock", "http_suite", "survived"), ("sales", "http_route", "survived")])
        self.assertTrue(all(r["tests"] == ["tests/test_app.py"] and r["replacement"] == "<=" for r in rows))
        self.put("tests/test_app.py", HTTP + BOUNDARIES)
        result = self.cli("--run", "--limit", "2")
        self.assertEqual(result["control"], "passed")
        self.assertEqual([(r["route"], r["association"], r["result"]) for r in result["candidates"]],
                         [("stock", "http_route", "killed"), ("sales", "http_route", "killed")])
        self.assertEqual((self.root / "api.py").read_bytes(), API.encode())

    def test_route_dispatch_and_ambiguous_requests(self):
        self.put("api.py", API.replace("handle_api", "route").replace("path, d", "route, d")
                 .replace("path ==", "route ==").replace("is not int", "!= int"))
        self.put("tests/test_app.py", (HTTP + BOUNDARIES).replace("handle_api", "route")
                 .replace("self.post('/api/stock'", "self.req('stock'"))
        args = ("--symbol", "route", "--limit", "2")
        result = self.cli(*args, "--run")
        self.assertEqual([(r["route"], r["result"]) for r in result["candidates"]],
                         [("stock", "killed"), ("sales", "killed")])
        self.put("tests/test_duplicate.py", HTTP + BOUNDARIES)
        self.assertEqual(self.cli(*args)["candidates"], [])

    def test_http_fallback_rejects_one_role_dynamic_calls_and_duplicate_handlers(self):
        self.put("api.py", API)
        self.put("tests/test_app.py", HTTP.replace("self.req('products'", "self.req(variable")
                 + "        # self.req('stock', {})\n")
        args = ("--file", "api.py")
        self.assertEqual([r["route"] for r in self.cli(*args)["candidates"]], ["sales"])
        self.put("tests/test_app.py", HTTP + BOUNDARIES)
        self.put("other_api.py", API)
        self.assertEqual(self.cli(*args)["candidates"], [])

    def test_no_secret_or_previous_run_data_and_no_mutation_on_failure(self):
        self.put(".env","not an input")
        self.put("dev.db","not an input")
        self.put("gradle.properties","not an input")
        self.put("test_price.py",SUITE+"""
        from pathlib import Path
        self.assertFalse(any(Path(p).exists() for p in ('.env','dev.db','gradle.properties','marker')))
        Path('marker').touch()
""")
        self.assertEqual(self.cli("--run")["candidates"][0]["result"],"survived")
        self.assertFalse((self.root/"marker").exists())
        self.put("test_price.py",SUITE+"        self.fail('erro anterior')\n")
        result=self.cli("--run",code=2)
        self.assertEqual(result["status"],"control_failed")
        self.assertNotIn("result",result["candidates"][0])

    def test_timeout_and_invalid_output_do_not_count(self):
        with patch("baliza.mutation._run_one",side_effect=TimeoutError):
            self.assertEqual(self.cli("--run",code=2)["status"],"timeout")
        with patch("baliza.mutation._run_one",side_effect=["passed","unknown"]):
            report=self.cli("--run",code=2)
            self.assertEqual(report["candidates"][0]["result"],"inconclusive")

    @skipUnless(shutil.which("node"),"Node não instalado")
    def test_node_cent_boundary_ignores_comments_and_strings(self):
        self.put("price.mjs","""export function over(paidCents,totalCents) {
  const unused = 'a > b'; // paidCents >= totalCents
  return paidCents > totalCents;
}
""")
        self.put("price.test.mjs","""import {test} from "node:test";
import assert from "node:assert/strict";
import {over} from "./price.mjs";
test('boundary',()=>{assert.equal(over(5,5),false);assert.equal(over(6,5),true);});
""")
        data=self.cli("--file","price.mjs","--run")
        self.assertEqual([x["replacement"] for x in data["candidates"]],[">=","> totalCents + 1"])
        self.assertTrue(all(x["result"]=="killed" for x in data["candidates"]))
