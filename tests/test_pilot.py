import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import shutil
from datetime import date,timedelta

HOME=Path(__file__).resolve().parents[1]

def call(*args,root=None,env=None):
    return subprocess.run(args,cwd=root,text=True,capture_output=True,env=env)

class Pilot(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"demo"
        shutil.copytree(HOME/"example",self.root,ignore=shutil.ignore_patterns("__pycache__"))
        self.env={**os.environ,"PYTHONPATH":str(HOME),"GIT_AUTHOR_NAME":"Teste local","GIT_AUTHOR_EMAIL":"fixture@example.invalid","GIT_COMMITTER_NAME":"Teste local","GIT_COMMITTER_EMAIL":"fixture@example.invalid","PYTHONDONTWRITEBYTECODE":"1"}
        self.git("init","-q")
        self.commit()

    def git(self,*args):
        r=call("git",*args,root=self.root,env=self.env)
        self.assertEqual(r.returncode,0,r.stderr);return r.stdout.strip()

    def commit(self):
        self.git("add",".");self.git("commit","-q","-m","fixture version")

    def cli(self,*args,expect=0):
        r=call(sys.executable,"-m","baliza","--root",str(self.root),*args,root=HOME,env=self.env)
        self.assertEqual(r.returncode,expect,(r.stdout,r.stderr));return json.loads(r.stdout or r.stderr)

    def file(self,p,text):
        f=self.root/p
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text(text,encoding="utf-8")

    def change(self,callback):
        p=self.root/"architecture.json"
        v=json.loads(p.read_text(encoding="utf-8"));callback(v);p.write_text(json.dumps(v,ensure_ascii=False),encoding="utf-8")

    def rules(self,expect):
        return {f["rule"] for f in self.cli("check",expect=expect)["findings"]}

    def character(self):
        r=call(sys.executable,"-m","unittest","discover","-s","tests","-q",root=self.root,env=self.env)
        self.assertEqual(r.returncode,0,r.stderr);return r.returncode

    def test_clean_baseline_and_characterization(self):
        self.assertTrue(self.cli("check","--all")["ok"]);self.character()

    def test_700_warns_699_does_not(self):
        self.file("orders/discount_rules.py","# x\n"*699);self.assertNotIn("tamanho",self.rules(0))
        self.file("orders/discount_rules.py","# x\n"*700);self.assertIn("tamanho",self.rules(0))

    def test_exact_teto_but_1001_blocks(self):
        self.file("orders/shipping_rates.py","# x\n"*1000);self.assertNotIn("teto_linhas",self.rules(0))
        self.file("orders/shipping_rates.py","# x\n"*1001);self.assertIn("teto_linhas",self.rules(1))

    def test_new_generic_names_fail(self):
        for name in ("parte1","modulo_01","utils2","helpers","01_estoque","novo"):
            self.file(f"orders/{name}.py","# x\n")
        got=self.cli("check",expect=1)
        self.assertEqual(len([f for f in got["findings"] if f["rule"]=="nome_generico"]),6)

    def test_exception_exact_only(self):
        self.file("orders/generated_rates.py","# x\n"*1300)
        self.change(lambda m:m["exceptions"].append({"path":"orders/generated_rates.py","kind":"generated","reason":"Tabela produzida pelo gerador local"}))
        self.assertTrue(self.cli("check")["ok"])
        self.file("orders/not_generated.py","# x\n"*1300)
        self.assertIn("teto_linhas",self.rules(1))

    def test_cross_module_private_and_undeclared(self):
        self.file("payments/wrong_entry.py","from orders.pricing import quote_order\n")
        self.assertIn("interface_privada",self.rules(1))
        self.file("orders/invalid_dependency.py","import payments\n")
        self.assertIn("fronteira",self.rules(1))

    def test_direct_module_attribute_is_checked(self):
        self.file("payments/internal_pull.py","import orders as port\nvalue=port.private_store\n")
        self.assertIn("atributo_privado",self.rules(1))
        self.file("payments/internal_pull.py","import orders as port\nvalue=port.quote_order(12, 2)\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_manifest_symbol_has_real_public_export(self):
        self.change(lambda m:m["modules"][0]["public"].append("fake_export"))
        self.cli("headers","--write")
        self.assertIn("export_inexistente",self.rules(1))

    def test_import_cycle_400_lines(self):
        self.env["PYTHONIOENCODING"]="cp1252"
        self.file("orders/shipping_rates.py","from .freight_zone import zone\n"+"# x\n"*399)
        self.file("orders/freight_zone.py","from .shipping_rates import rate\n"+"# x\n"*399)
        self.assertIn("ciclo",self.rules(1))

    def test_public_import_no_false_positive(self):
        self.file("payments/transfer_totals.py","from orders import quote_order as quote\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_dynamic_public_and_private(self):
        path="payments/import_choice.py"
        for src, rule in (
            ("from importlib import import_module as pick\npick('orders.pricing')\n", "interface_privada"),
            ("import importlib as lib\np=lib.import_module('orders')\nx=p.hidden\n", "interface_privada"),
            ("import importlib\nx=getattr(importlib.import_module('orders'), 'internal')\n", "interface_privada"),
            ("from builtins import __import__ as get\nget('orders.pricing')\n", "interface_privada"),
            ("from importlib import import_module\nname='orders'\nimport_module(name)\n", "import_dinamico_indeterminado"),
        ):
            with self.subTest(rule=rule, src=src):
                self.file(path,src)
                self.assertIn(rule,self.rules(1))
        self.file(path,"import importlib as lib\np=lib.import_module('orders')\nquote=p.quote_order\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_reexport_of_private_symbol_paired_with_named_contract(self):
        self.file("orders/pricing.py","def _calculator(price, quantity):\n    return price*quantity\ndef quote_order(price, quantity):\n    return _calculator(price, quantity)\n")
        self.file("orders/__init__.py","from .pricing import _calculator as implementation\nquote_order=implementation\n")
        self.cli("headers","--write")
        self.assertIn("reexport_privado",self.rules(1))
        self.file("orders/__init__.py","from .pricing import quote_order\n")
        self.cli("headers","--write")
        self.assertTrue(self.cli("check")["ok"])

    def test_loader_resolves_parent_to_private_owner_and_allows_public_name(self):
        path="payments/adapters/lookup.py"
        self.file(path,"from importlib.util import spec_from_file_location as load\nfrom pathlib import Path\nload('fixture', Path(__file__).parent / '../../orders/pricing.py')\n")
        self.assertIn("import_por_caminho",self.rules(1))
        self.file(path,"from orders import quote_order\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_relative_named_import_crossing_package_boundary(self):
        self.file("payments/lookup.py","from ..orders import quote_order\n")
        self.assertIn("import_relativo_invalido",self.rules(1))
        self.file("payments/lookup.py","from orders import quote_order\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_path_resolution_rejects_links_even_if_followed_by_parent(self):
        self.file("orders/rate_probe.py","x=1\n")
        linked=self.root/"orders"/"linked"
        try:
            linked.symlink_to(self.root/"payments",target_is_directory=True)
        except OSError as e:
            self.skipTest(f"Symlink indisponível: {e}")
        self.file("orders/path_probe.py","from runpy import run_path as run\nrun('orders/linked/../rate_probe.py')\n")
        self.assertIn("import_caminho_nao_confiavel",self.rules(1))
        self.file("orders/path_probe.py","from .rate_probe import x\n")
        self.assertTrue(self.cli("check")["ok"])

    def test_cli_human_and_json_exit_codes_match(self):
        def human():
            return call(sys.executable,"-m","baliza","--root",str(self.root),"check","--format","text",root=HOME,env=self.env)
        green=human()
        self.assertEqual(green.returncode,0)
        self.assertIn("Architecture: OK",green.stdout)
        self.file("payments/path_probe.py","from orders.pricing import quote_order\n")
        red=human()
        self.assertEqual(red.returncode,1)
        self.assertIn("ERRO [interface_privada] payments/path_probe.py",red.stdout)
        self.assertIn("interface_privada", self.rules(1))

    def test_explain_version_and_manifest_fingerprint(self):
        version=call(sys.executable,"-m","baliza","--version",root=HOME,env=self.env)
        self.assertEqual(version.returncode,0,version.stderr)
        original=self.cli("check","--json")
        self.assertIn(original["checker_version"],version.stdout)
        manifest=self.root/"architecture.json"
        self.assertEqual(original["manifest_sha256"],sha256(manifest.read_bytes()).hexdigest())
        # A bytewise change, even when semantically neutral, makes a new benchmark input.
        manifest.write_bytes(manifest.read_bytes()+b"\n")
        updated=self.cli("check","--json")
        self.assertNotEqual(updated["manifest_sha256"],original["manifest_sha256"])
        explain=call(sys.executable,"-m","baliza","--root",str(self.root),"explain","payments/checkout.py",root=HOME,env=self.env)
        self.assertEqual(explain.returncode,0,explain.stderr)
        self.assertIn("# Pode chamar: orders",explain.stdout)
        self.assertIn("# Testes: tests/test_checkout.py",explain.stdout)

    def test_header_disagreement_blocks_then_generation_is_idempotent(self):
        self.change(lambda m:m["modules"][0].update(caveat="Não misturar moeda."))
        self.assertIn("mapa_desatualizado",self.rules(1))
        self.assertEqual(self.cli("headers","--write")["stale"],["orders/__init__.py"])
        self.assertEqual(self.cli("headers","--write")["stale"],[])
        self.assertTrue(self.cli("check")["ok"])

    def test_legacy_obligation_characterize_then_split(self):
        f=self.root/"orders/pricing.py"
        source=f.read_text(encoding="utf-8")
        self.file("orders/pricing.py",source+"# legado\n"*1200)
        self.commit();self.character()
        self.assertIn("legado_pendente",self.rules(0))
        self.file("orders/pricing.py",source+"# legado\n"*1199)
        self.assertIn("legado_desmembrar",self.rules(1))
        self.file("orders/pricing.py","from .modulo_01 import quote_order\n")
        self.file("orders/modulo_01.py",source)
        self.character()
        self.assertIn("nome_generico",self.rules(1))
        (self.root/"orders/modulo_01.py").unlink()
        self.file("orders/pricing.py","from .order_totals import quote_order\n")
        self.file("orders/order_totals.py",source)
        self.character()
        self.assertTrue(self.cli("check")["ok"])

    def test_emergency_does_not_hide_cycling_or_growth(self):
        self.file("orders/shipping_rates.py","# x\n"*1200);self.commit()
        self.change(lambda m:m["urgent_legacy"].append({"path":"orders/shipping_rates.py","reason":"Incidente crítico","issue":"INC-014","until":str(date.today()+timedelta(days=3))}))
        self.file("orders/shipping_rates.py","# y\n"*1200)
        self.assertIn("legado_emergencial",self.rules(0))
        self.file("orders/shipping_rates.py","# y\n"*1201)
        self.assertIn("legado_desmembrar",self.rules(1))

    def test_manifest_paths_confined(self):
        self.change(lambda m:m["modules"][0].update(tests=["../elsewhere.py"]))
        self.assertFalse(self.cli("check",expect=2)["ok"])

    def test_cannot_silently_adopt_unmapped_new_package(self):
        self.file("hidden_package/unmapped_logic.py","x = 1")
        self.assertIn("fora_do_manifesto",self.rules(1))

if __name__=="__main__": unittest.main()
