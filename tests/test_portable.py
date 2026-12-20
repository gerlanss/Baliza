"""Multilingual read mode without turning navigation into approval."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza.git_scope import git
from baliza.install import install, inspect, read_state, remove
from baliza.portable import Project, read
from baliza.portable_cli import EVIDENCE
from baliza.bundle import prepare


class Portable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.root = self.home / "loja"
        self.put("tsconfig.json", '{"compilerOptions":{"paths":{"@/*":["./src/*"]}}}')
        self.put("src/payment.ts", "export function settle(n: number){return n;}\n")
        self.put("src/app/(store)/sale/page.tsx",
                 "import {settle as pay} from '@/payment';\nexport default function Sale(){ return pay(3); }\n")
        self.put("tests/sale.test.ts", "import {settle} from '../src/payment';\nsettle(2);\n")
        self.put("contratos/loja.sema", "module demo {\n task venda {\n impl {\n typescript: src.Sale\n }\n }\n}\n")

    def put(self, path, text):
        p = self.root/path
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text,encoding="utf8")

    def cli(self,*args,code=0):
        with redirect_stdout(StringIO()) as out:
            result = main(["--root",str(self.root),*args])
        self.assertEqual(result,code,out.getvalue())
        return out.getvalue()

    def repo(self):
        git(self.root,"init","-q","--template=")
        git(self.root,"-c","core.autocrlf=false","add",".")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","base")

    def test_graph_aliases_contracts_and_routes(self):
        scan = json.loads(self.cli("scan","--json"))
        self.assertEqual(scan["routes"][0]["route"],"/sale")
        self.assertEqual(scan["languages"],{"TypeScript":3})
        result = json.loads(self.cli("impact","src/payment.ts","--symbol","settle","--json"))
        self.assertEqual([r["name"] for r in result["consumers"]],["Sale"])
        self.assertEqual(result["contracts"][0]["name"],"demo.venda")
        self.assertEqual(result["tests"][0]["path"],"tests/sale.test.ts")
        self.assertEqual(result["totals"]["consumers"],1)
        self.assertIn("function settle",self.cli("explain","src/payment.ts","--line","1"))
        self.assertEqual(result["mode"],"portable")
        self.assertEqual(result,json.loads(self.cli("--portable","impact","src/payment.ts",
                                                    "--symbol","settle","--portable","--json")))

    def test_cache_and_memory_recheck_inputs(self):
        args = ("impact","src/payment.ts","--symbol","settle","--session","s")
        self.assertTrue(self.cli(*args))
        with patch("baliza.portable.analyze", side_effect=AssertionError("análise repetida")):
            self.assertFalse(self.cli(*args))
            self.assertTrue(self.cli(*args,"--full"))
        self.put("tsconfig.json","{}")
        self.assertIn("--full",self.cli(*args))
        self.assertEqual(json.loads(self.cli(*args,"--json"))["consumers"],[])

    def test_exclusions_and_confined_paths(self):
        for p in ["node_modules/bad.js",".next/app.js",".tmp/tmp.py",".env",".baliza/runtime/baliza/module.py",
                  ".codex/conf.js","web/model.min.js","prisma/dev.db"]:
            self.put(p,"function secret() {}")
        self.assertEqual(len(Project(self.root).records),3)
        with self.assertRaises(ValueError):
            Project(self.root).query("../other.ts")
        self.put("only.ts","export function same(){}\nexport function same(){}")
        with self.assertRaises(ValueError):
            Project(self.root).query("only.ts","same")
        with self.assertRaises(ValueError):
            Project(self.root).query("only.ts",line=90)

    def test_does_not_follow_links(self):
        other = self.home/"other"
        other.mkdir()
        (other/"a.ts").write_text("bad",encoding="utf8")
        try:
            (self.root/"link").symlink_to(other,target_is_directory=True)
        except OSError as e:
            self.skipTest(str(e))
        self.assertNotIn("link/a.ts",read(self.root)[0])

    def test_new_unresolved_import_only_and_no_false_success(self):
        self.put("src/legacy.ts","import {x} from './gone';\n")
        self.repo()
        self.put("src/legacy.ts","import {x} from './gone';\n// edit\n")
        self.put("src/add.ts","/*\nimport {fake} from './bogus';\n*/\nimport {y} from './lost';\n")
        data = json.loads(self.cli("--portable","check","--json"))
        self.assertEqual(data["status"],"sem_fronteiras")
        self.assertEqual([r["path"] for r in data["findings"]],["src/add.ts"])
        self.assertIn("./lost",data["findings"][0]["note"])
        self.put("src/lost.ts","export const y = 3;")
        self.assertFalse(json.loads(self.cli("--portable","check","--editing"))["findings"])
        self.assertFalse(json.loads(self.cli("--portable","check","--all","--require-boundaries",code=1))["ok"])
        with redirect_stderr(StringIO()):
            self.cli("check","--all",code=2)
            tests=json.loads(self.cli("--portable","health","--tests","--json"))
            self.assertIn("scenarios",tests)
            self.cli("--portable","check","--performance",code=2)

    def test_new_project_guidance_uses_portable_check_without_git(self):
        self.assertFalse((self.root/".git").exists())
        with redirect_stderr(StringIO()) as err:
            self.cli("--portable","check",code=2)
        self.assertIn("--portable check --all",err.getvalue())
        result = json.loads(self.cli("--portable","check","--all"))
        self.assertEqual(result["status"],"sem_fronteiras")

    def test_explicit_command_bound_to_inputs_never_certifies_coverage(self):
        args = ("--portable","test","--run","--",sys.executable,"-B","-I","-S","-c")
        self.assertEqual(json.loads(self.cli(*args,"assert True # private-argument"))["exit_code"],0)
        self.assertNotIn("private-argument",(self.root/EVIDENCE).read_text(encoding="utf8"))
        status = ("--portable","check","--all","--test-status")
        data = json.loads(self.cli(*status))
        self.assertEqual(data["command"]["status"],"aprovado")
        self.assertEqual(data["tests"]["status"],"nao_verificado")
        self.put("prisma/schema.prisma","model Sale {}")
        self.assertEqual(json.loads(self.cli(*status))["command"]["reason"],"resultado_desatualizado")
        self.assertEqual(json.loads(self.cli(*args,"raise SystemExit(1)",code=1))["status"],"falhou")
        self.assertEqual(json.loads(self.cli(*args,"open('new.ts','w').close()",code=2))["reason"],"codigo_mudou")
        with redirect_stderr(StringIO()):
            self.cli("--portable","test","--run",code=2)

    def test_renamed_target_rechecks_unchanged_clients(self):
        self.repo()
        (self.root/"src/payment.ts").rename(self.root/"src/moved.ts")
        result = json.loads(self.cli("--portable","check","--editing"))
        self.assertEqual({f["path"] for f in result["findings"]},
                         {"tests/sale.test.ts","src/app/(store)/sale/page.tsx"})

    def test_codex_preview_apply_doctor_uninstall_and_advisory(self):
        self.repo()
        self.assertEqual(install(self.root,portable=True)["action"],"plan")
        self.assertFalse((self.root/".codex").exists())
        install(self.root,True,portable=True)
        state = read_state(self.root)
        self.assertFalse(inspect(self.root,state)["hook_mismatch"])
        self.assertFalse((self.root/".agents").exists())
        self.put("src/missing.ts","import {a} from './unknown';")
        script = self.root/".baliza/runtime/baliza/hook_runtime.py"
        def event():
            args = [sys.executable,"-I","-B","-S",str(script),"--root",str(self.root),
                    "--base",state["baseline"],"--event","PostToolUse","--portable"]
            data = dict(cwd=str(self.root),hook_event_name="PostToolUse",session_id="session")
            import os
            return subprocess.run(args,input=json.dumps(data),capture_output=True,text=True,check=True,
                                  env=dict(os.environ,BALIZA_CONCENTRATION="1")).stdout
        self.assertIn("import_local",event())
        self.assertEqual(json.loads(event()),{})
        self.assertEqual(remove(self.root,True)["action"],"removed")
        self.assertFalse(script.exists())

    def test_portable_receipts_before_onboarding_are_still_recognized(self):
        self.repo()
        receipt = self.root/".baliza/install.json"
        from baliza import RUNTIME_140, RUNTIME_FILES
        for version in ("1.0.6", "1.2.0", "1.3.0", "1.3.1", "1.3.2", "1.3.3", "1.3.4", "1.3.5", "1.4.0"):
            with self.subTest(version=version):
                install(self.root, True, portable=True)
                state = json.loads(receipt.read_bytes())
                state["version"] = version
                for name in set(RUNTIME_FILES) - set(RUNTIME_140):
                    added = ".baliza/runtime/baliza/" + name
                    del state["files"][added]
                    (self.root/added).unlink()
                ignore_file = ".baliza/runtime/baliza/ignore.py"
                if version not in ("1.3.5", "1.4.0"):
                    del state["files"][ignore_file]
                    (self.root/ignore_file).unlink()
                new_file = ".baliza/runtime/baliza/onboarding.py"
                if version in ("1.0.6", "1.2.0"):
                    del state["files"][new_file]
                    (self.root/new_file).unlink()
                receipt.write_text(json.dumps(state), encoding="utf8")
                self.assertFalse(inspect(self.root, read_state(self.root))["hook_mismatch"])
                self.assertEqual(remove(self.root, True)["action"], "removed")
                self.assertEqual(install(self.root, True, portable=True)["action"], "installed")
                self.assertTrue((self.root/ignore_file).is_file())
                self.assertEqual(remove(self.root, True)["action"], "removed")

    def test_portable_bundles_load_real_checker(self):
        self.repo()
        for agent in ("opencode","harness"):
            out = self.home/agent
            package = prepare(self.root,agent,out,portable=True)
            self.assertFalse(package["activated"])
            self.assertFalse((out/"skills").exists())
            self.assertTrue(json.loads((out/"project.json").read_bytes())["portable"])
            self.put("src/bad.ts","import {x} from './missing';")
            code = ("import './index.mjs'; import {inspect, integrationPrompt} from './bridge.mjs';"
                    "console.log(await integrationPrompt(process.argv[1]));"
                    "console.log(await inspect(process.argv[1],process.argv[2]));")
            proc = subprocess.run(["node","--input-type=module","-e",code,str(self.root),agent],
                                  cwd=out,capture_output=True,check=True)
            self.assertIn(b"import_local",proc.stdout)
            self.assertIn(b"Would you like to integrate Baliza into this project?",proc.stdout)

    def test_manual_guides_do_not_change_project_instructions(self):
        self.put("AGENTS.md","Regra local.")
        self.repo()
        for agent in ("kimi","zcode","generic"):
            out = self.home/agent
            data = prepare(self.root,agent,out,portable=True)
            self.assertFalse(data["activated"])
            self.assertEqual(data["mode"],"markdown")
            guide=(out/"BALIZA.md").read_text(encoding="utf8")
            self.assertLess(guide.index("preference"),guide.index("impact"))
            self.assertIn("response in their own words",guide)
            self.assertIn("baliza preference --answer",guide)
            self.assertIn("wait for a response",guide)
            proc = subprocess.run([sys.executable,"-B","-I","-S",str(out/"consult.py"),
                                   "impact","src/payment.ts","--symbol","settle","--json"],
                                  cwd=out,capture_output=True,check=True)
            self.assertEqual(json.loads(proc.stdout)["totals"]["consumers"],1)
            if agent=="generic":
                command=[sys.executable,"-B","-I","-S",str(out/"consult.py"),"preference"]
                question=subprocess.run(command,cwd=out,capture_output=True,check=True)
                self.assertEqual(json.loads(question.stdout)["status"],"ask")
                denied=subprocess.run(command+["--answer","Sim"],cwd=out,capture_output=True)
                self.assertNotEqual(denied.returncode,0)
                self.assertFalse((self.root/".baliza/preferences/integracao.txt").exists())
        self.assertEqual((self.root/"AGENTS.md").read_text(encoding="utf8"),"Regra local.")
