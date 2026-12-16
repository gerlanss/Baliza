"""Exercise the actual CLI and installed Stop with disposable projects."""
import json
from pathlib import Path
import sys
import unittest
import test_installer


class TestGateContract(unittest.TestCase):
    def setUp(self):
        self.f=test_installer.Installer()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.cli("install","--apply")

    def config(self,args):
        p=self.f.root/"architecture.json"
        spec=json.loads(p.read_bytes())
        spec["test_command"]=args
        p.write_text(json.dumps(spec),encoding="utf-8")

    def stop(self, retry=False):
        p=self.f.root/".baliza/runtime/baliza/hook_runtime.py"
        b=self.f.git("rev-parse","HEAD")
        event={"hook_event_name":"Stop","cwd":str(self.f.root),"stop_hook_active":retry}
        return json.loads(self.f.run_ok([sys.executable,"-B",str(p),"--root",str(self.f.root),
                       "--base",b,"--event","Stop"],input=json.dumps(event)))

    def test_stale_and_failed_evidence_block_and_history_survives(self):
        self.config(["python","-m","unittest","discover","-s","tests"])
        self.assertEqual(self.stop()["decision"],"block")
        self.assertEqual(self.f.cli("doctor")["last_stop"]["tests"]["reason"],"sem_resultado")
        self.assertEqual(self.f.cli("test","--run")["status"],"aprovado")
        self.assertEqual(self.stop(retry=True),{})
        audited=self.f.cli("doctor")["last_stop"]
        self.assertEqual(audited["status"],"aprovado")
        self.assertEqual(audited["previous"]["tests"]["reason"],"sem_resultado")
        src=self.f.root/"orders/pricing.py"
        old_time=src.stat().st_mtime_ns
        import os
        src.write_bytes(src.read_bytes()+b"\n# Harmless fixture edit.\n")
        os.utime(src,ns=(old_time,old_time))
        self.assertEqual(self.stop()["decision"],"block")
        stale=self.f.cli("check","--test-status")["tests"]
        self.assertEqual(stale["reason"],"resultado_desatualizado")
        test=self.f.root/"tests/test_checkout.py"
        test.write_text("import unittest\nclass Fail(unittest.TestCase):\n def test_bad(self): self.assertFalse(True)\n",encoding="utf-8")
        self.assertEqual(self.f.cli("test","--run",expect=1)["status"],"falhou")
        self.assertIn("falha registrada",self.stop()["reason"])
        latest=self.f.cli("doctor")["last_stop"]
        self.assertEqual(latest["architecture"]["status"],"aprovado")
        self.assertEqual(latest["tests"]["status"],"falhou")
        self.assertEqual(latest["previous"]["tests"]["reason"],"resultado_desatualizado")
        self.assertNotIn("previous",latest["previous"])

    def test_no_command_records_not_verified_without_running_anything(self):
        self.assertIn("nenhum test_command",self.stop()["systemMessage"])
        rec=self.f.cli("doctor")["last_stop"]
        self.assertEqual(rec["status"],"nao_verificado")
        self.assertEqual(rec["architecture"]["status"],"aprovado")
        self.assertEqual(rec["tests"]["reason"],"sem_comando")
        self.assertFalse((self.f.root/".baliza/last-tests.json").exists())

    def test_frontend_changes_invalidate_evidence_without_claiming_ui_analysis(self):
        self.config(["python","-m","unittest","discover","-s","tests"])
        asset=self.f.root/"app.js"
        asset.write_text("const price=1;", encoding="utf-8")
        self.assertEqual(self.f.cli("test","--run")["status"],"aprovado")
        asset.write_text("const price=2;", encoding="utf-8")
        result=self.f.cli("check","--test-status","--all")
        self.assertEqual(result["tests"]["reason"],"resultado_desatualizado")
        coverage=result["coverage"]
        self.assertIn("orders/pricing.py",coverage["analyzed_files"])
        self.assertNotIn("app.js",coverage["analyzed_files"])
        self.assertIn("app.js",coverage["test_inputs"])
        self.assertEqual(coverage["behavior_coverage"],"nao_medida")
        self.assertFalse(any(x.startswith(".baliza/") for x in coverage["test_inputs"]))

    def test_stop_does_not_execute_suite_and_timeout_is_not_verification(self):
        self.config(["python","-m","unittest","discover","-s","tests"])
        sentinel=self.f.root/"ran-test-fixture"
        test=self.f.root/"tests/test_checkout.py"
        test.write_text("from pathlib import Path\nimport unittest,time\n"
                        "Path('ran-test-fixture').touch()\n"
                        "class Timeout(unittest.TestCase):\n def test_slow(self): time.sleep(3)\n",
                        encoding="utf-8")
        self.assertEqual(self.stop()["decision"],"block")
        self.assertFalse(sentinel.exists())
        res=self.f.cli("test","--run","--timeout","1",expect=2)
        self.assertEqual(res["reason"],"timeout")
        self.assertEqual(self.stop()["decision"],"block")

    def test_unsupported_command_and_empty_suite_do_not_pass(self):
        self.config(["other-command","--anything"])
        self.assertFalse(self.f.cli("check",expect=2)["ok"])
        self.config(["python","-m","unittest","discover","-s","tests"])
        (self.f.root/"tests/test_checkout.py").write_text("# No tests.\n",encoding="utf-8")
        res=self.f.cli("test","--run",expect=2)
        self.assertEqual(res["status"],"nao_verificado")
        self.assertEqual(res["reason"],"nenhum_teste")
