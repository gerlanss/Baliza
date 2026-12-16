import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import test_installer
from baliza.hook_runtime import AUDIT, event_result

GREEN={"status":"aprovado","configured":True,"reason":None}

def ready():
    return [{"rule":"interface_privada","path":"example.py","note":"use the public API"}],"com_fronteiras",GREEN

class StopUnit(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        (self.root/".baliza").mkdir()

    def stop(self, **kwargs):
        return event_result(self.root,"a"*40,"Stop",
                            {"hook_event_name":"Stop","cwd":str(self.root),"tool_input":"private payload",**kwargs})

    def evidence(self):
        return json.loads((self.root/AUDIT).read_bytes())

    def test_green_and_uncovered_have_distinct_evidence(self):
        for mode,status in [("com_fronteiras","aprovado"),("sem_fronteiras","sem_fronteiras")]:
            with self.subTest(mode=mode), patch("baliza.hook_runtime.report",return_value=([],mode,GREEN)):
                out=self.stop()
                self.assertEqual(self.evidence()["status"],status)
                self.assertEqual("systemMessage" in out,mode=="sem_fronteiras")
        self.assertNotIn("private payload",(self.root/AUDIT).read_text(encoding="utf-8"))
        self.assertNotIn(str(self.root),(self.root/AUDIT).read_text(encoding="utf-8"))

    def test_partial_coverage_is_never_recorded_as_green(self):
        with patch("baliza.hook_runtime.report",return_value=([], "aprovado_parcial",GREEN)):
            self.assertIn("cobertura parcial",self.stop()["systemMessage"])
            self.assertEqual(self.evidence()["status"],"aprovado_parcial")
            self.assertFalse(self.evidence()["blocked"])

    def test_stop_reruns_and_reports_result_on_retry(self):
        with patch("baliza.hook_runtime.report",side_effect=[ready(),ready(),([], "com_fronteiras",GREEN)]) as run:
            self.assertEqual(self.stop()["decision"],"block")
            self.assertTrue(self.evidence()["blocked"])
            self.assertIn("interface_privada",self.stop(stop_hook_active=True)["systemMessage"])
            self.assertEqual(self.evidence()["status"],"violacao")
            self.assertTrue(self.evidence()["retry"])
            self.assertEqual(self.stop(stop_hook_active=True),{})
            self.assertEqual(self.evidence()["status"],"aprovado")
            self.assertEqual(run.call_count,3)

    def test_timeout_and_check_failure_are_not_green(self):
        for value,reason in [(subprocess.TimeoutExpired("check",8),"timeout"),(None,"check_falhou"),(ValueError(),"resposta_invalida")]:
            with self.subTest(reason=reason):
                with patch("baliza.hook_runtime.report",side_effect=[value,value]):
                    self.assertEqual(self.stop()["decision"],"block")
                    self.assertEqual(self.evidence()["reason"],reason)
                    self.assertIn("não verificado",self.stop(stop_hook_active=True)["systemMessage"])
                    self.assertEqual(self.evidence()["status"],"nao_verificado")

    def test_wrong_root_is_not_silently_green(self):
        with patch("baliza.hook_runtime.report") as run:
            self.assertIn("não verificado",self.stop(cwd=str(self.root.parent))["systemMessage"])
            self.assertFalse((self.root/AUDIT).exists())
            run.assert_not_called()

class Coverage(unittest.TestCase):
    def test_empty_manifest_is_explicit_and_strict_is_opt_in(self):
        fixture=test_installer.Installer()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        (fixture.root/"architecture.json").write_text('{"schema":1,"modules":[]}',encoding="utf-8")
        out=fixture.cli("check")
        self.assertTrue(out["ok"])
        self.assertEqual(out["status"],"sem_fronteiras")
        self.assertEqual(out["coverage"]["declared_modules"],0)
        strict=fixture.cli("check","--require-boundaries",expect=1)
        self.assertIn("fronteiras_nao_declaradas",{f["rule"] for f in strict["findings"]})
        self.assertFalse(strict["ok"])
