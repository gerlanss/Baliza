"""Casos de aceitação da versão 1.0. Comandos reais em raízes Git descartáveis."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import shutil

from baliza import hook_runtime, portable, structure
from baliza.__main__ import main
from baliza.git_scope import git
from baliza.install import last_stop


class Release(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        self.put("domain.ts","export const receiptModes = ['CARD','PIX','CASH'];\n")
        self.put("ui.ts","export const n = 1;\n")
        self.commit()

    def put(self,path,body):
        p=self.root/path
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_bytes(body.encode())

    def commit(self):
        git(self.root,"add",".")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","base")
        self.ref=git(self.root,"rev-parse","HEAD").decode().strip()

    def cli(self,*args,code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            actual=main(["--root",str(self.root),*args])
        self.assertEqual(actual,code,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue()) if out.getvalue() else None

    def event(self,kind="PostToolUse",session="A"):
        event=dict(cwd=str(self.root),session_id=session,hook_event_name=kind)
        return hook_runtime.event_result(self.root,self.ref,kind,event,portable=True)

    def test_incremental_cache_current_and_baseline(self):
        self.put("ui.ts","const methods=['CARD','PIX','CASH'];\n")
        with patch.object(portable,"_facts",wraps=portable._facts) as facts:
            args=("--portable","check","--editing")
            self.assertTrue(self.cli(*args)["findings"])
            self.assertEqual(facts.call_count,3)
            facts.reset_mock()
            self.assertTrue(self.cli(*args)["findings"])
            self.assertEqual(facts.call_count,0)
            self.put("ui.ts","\nconst methods=['CARD','PIX','CASH'];\n")
            self.assertTrue(self.cli(*args)["findings"])
            self.assertEqual(facts.call_count,1)

    def test_dismissal_does_not_suppress_evidence_change_or_error(self):
        self.put("ui.ts","const methods=['CARD','PIX','CASH'];\n")
        row,=self.cli("review","--changed")["findings"]
        args=("dismiss","--session","A","--key",row["key"])
        self.cli(*args)
        self.assertEqual(self.event(),{})
        self.assertIn("lista_duplicada",str(self.event(session="B")))
        self.assertEqual(self.cli("review")["total"],1)
        self.put("ui.ts","\nconst methods=['CARD','PIX','CASH'];\n")
        self.assertEqual(self.event(),{})
        self.cli(*args,"--undo")
        self.assertIn("lista_duplicada",str(self.event()))
        self.cli(*args)
        self.put("other.ts","const types=['CARD','PIX','CASH'];\n")
        self.assertIn("lista_duplicada",str(self.event()))
        self.put("ui.ts","//\n"*1001)
        self.assertIn("teto_linhas",str(self.event()))
        self.assertEqual(self.event("Stop")["decision"],"block")

    def test_sources_and_context_for_target(self):
        self.put("ui.ts","const methods=['CARD','PIX','CASH'];\nexport function show(){return methods;}\n")
        result=self.cli("impact","ui.ts","--symbol","show","--json")
        self.assertEqual(result["sources"][0]["name"],"receiptModes")
        self.assertEqual(result["sources"][0]["for_paths"],["ui.ts"])
        self.assertEqual(self.cli("review","--file","ui.ts")["sources"][0]["path"],"domain.ts")

    def test_one_advisory_or_only_errors(self):
        size=dict(rule="tamanho",severity="aviso",path="a.ts",note="700 linhas")
        other=dict(size,rule="import_local",note="arquivo ausente")
        first=hook_runtime.describe([size,other])
        self.assertEqual(first.count("Aviso"),1)
        error=dict(size,severity="erro",rule="teto_linhas",note="1001 linhas")
        self.assertEqual(hook_runtime.describe([size,error,other]),hook_runtime.describe([error]))

    def test_initial_test_does_not_count_as_losing_coverage(self):
        from baliza import advice
        self.put("limit.ts","export function accept(n:number){return n>=10;}")
        self.commit()
        self.put("tests/limit.test.ts",'''import {accept} from "../limit";
test("large",()=>{expect(accept(12)).toBe(true);});''')
        project=portable.Project(self.root,persist=False)
        self.assertTrue(advice.groups(project)[0]["gaps"])
        self.assertEqual(advice.validation(project,{"tests/limit.test.ts"},self.ref),[])

    def test_delta_detects_replacement_without_a_net_increase(self):
        self.put("ui.ts","const methods=['CARD','PIX','CASH'];\n")
        self.commit()
        self.put("ui.ts","const methods=['DEBIT','CREDIT','CASH'];\n")
        self.put("domain.ts","export const order=['DEBIT','CREDIT','CASH'];\n")
        data=self.cli("debt")
        dup=data["metrics"]["duplicates"]
        self.assertEqual((dup["delta"],dup["opened"],dup["resolved"]),(0,1,1))
        self.assertFalse((self.root/".baliza").exists())
        with patch("baliza.review.before_bounded",return_value=None):
            report=self.cli("debt")
            self.assertTrue(report["partial"])
            self.assertNotIn("metrics",report)

    def test_deletions_and_cycles(self):
        self.put("ui.ts","import {rule} from './domain';\nexport const n=1;")
        self.put("domain.ts","import {n} from './ui';\nexport const rule=n;")
        self.assertEqual(self.cli("debt")["metrics"]["cycles"]["opened"],1)
        self.commit()
        (self.root/"ui.ts").unlink()
        self.assertEqual(self.cli("debt")["metrics"]["cycles"]["resolved"],1)
        groups=list(structure.cycles({str(i):{str((i+1)%1500)} for i in range(1500)}))
        self.assertEqual(len(groups[0]),1500)

    def test_nested_python_and_no_legacy_nag(self):
        fn="def price(a,b,c,d):\n    if a:\n        if b:\n            if c:\n                if d:\n                    return 1\n    return 2\n"
        self.put("price.py",fn)
        self.assertEqual(self.cli("debt")["metrics"]["complexity"]["opened"],1)
        self.commit()
        self.put("price.py","\n"+fn)
        self.assertEqual(self.cli("review","--changed")["total"],0)
        self.assertEqual(self.event(),{})

    def test_untested_and_static_scenarios_without_execution(self):
        self.put("limit.ts","export function accept(n:number){return n>=10;}")
        empty=self.cli("scenarios","--changed")
        self.assertEqual(empty["without_tests"][0]["name"],"accept")
        self.assertEqual(self.cli("debt")["metrics"]["untested"]["opened"],1)
        self.commit()
        self.put("tests/limit.test.ts",'''import {accept} from "../limit";
test("large",()=>{expect(accept(12)).toBe(true);});''')
        data=self.cli("scenarios","--changed")
        self.assertEqual(data["missing"],2)
        self.assertEqual(self.cli("debt")["metrics"]["gaps"]["opened"],0)
        self.assertEqual(self.cli("--portable","health","--tests","--json")["scenarios"][0]["gaps"],2)

    @skipUnless(shutil.which("node"),"Node não instalado")
    def test_validation_once_then_green_and_invalidated(self):
        self.put("price.mjs","export function accept(n){return n>=10;}\n")
        src="""import test from 'node:test';
import assert from 'node:assert/strict';
import {accept} from './price.mjs';
test('large',()=>{assert.equal(accept(12),true);});
"""
        self.put("price.test.mjs",src)
        args=("--portable","test","--run","--","node","--test","price.test.mjs")
        self.assertEqual(self.cli(*args)["tests"]["status"],"aprovado")
        self.assertEqual(self.event(),{})
        first=self.event("Stop")
        self.assertIn("lacuna_teste",str(first))
        self.assertLessEqual(len(first["systemMessage"].encode()),300)
        self.assertEqual(self.event("Stop"),{})
        self.assertEqual(last_stop(self.root)["tests"]["count"],1)
        self.put("price.test.mjs",src+"test('other',()=>{assert.ok(accept(10));assert.ok(!accept(9));});")
        self.assertIn("não verificados",str(self.event("Stop")))
        self.cli(*args)
        self.assertEqual(self.event("Stop"),{})
        self.put("price.test.mjs",src.replace("accept(12)","accept(9)"))
        self.cli(*args,code=1)
        self.assertEqual(self.event("Stop")["decision"],"block")

    def test_dry_run_for_independent_tested_function_in_small_module(self):
        for name in ("sales","users","items"):
            self.put(name+".py",f"def {name}_count():\n    return 1\n")
        self.put("app.py","".join(f"from {n} import {n}_count\ndef get_{n}():\n    return {n}_count()\n"
                                  for n in ("sales","users","items"))+
                 "def delivery_cost(amount):\n    tax = amount * 2\n    value = tax + 3\n    return value\n")
        self.put("tests/test_app.py","import unittest\nfrom app import delivery_cost\nclass T(unittest.TestCase):\n"
                 "    def test_tax(self): self.assertEqual(delivery_cost(2),7)\n")
        self.cli("preference","--answer","sim")
        plan=self.cli("integrate","--auto")
        self.assertEqual(plan.get("extractions"),[["app.py","delivery_cost","delivery_cost.py"]])
        self.assertFalse((self.root/"delivery_cost.py").exists())
        applied=self.cli(*plan["next"])
        self.assertEqual(applied["verification"],"passed")
        status=self.cli("--portable","check","--all","--test-status")["tests"]
        self.assertEqual(status["status"],"aprovado")
        self.cli("integrate","--undo","--apply")
        self.assertFalse((self.root/"delivery_cost.py").exists())
