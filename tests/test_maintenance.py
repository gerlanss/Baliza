"""Local decisions, verifiable relations, and a concise handoff to another agent."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza import advice, hook_runtime, maintenance
from baliza.git_scope import git
from baliza.portable import Project

PAYMENTS = '''"""Post payments to the ledger without losing customer credit."""
from ledger import post

def charge(conn, order):
    conn.execute("BEGIN IMMEDIATE")
    return post(conn, order)
'''
SHOP = {
    "payment.py": PAYMENTS,
    "ledger.py": "def post(conn, order): return order\n",
    "app.py": "from payment import charge\n",
    "tests/test_checkout.py": ("import payment, unittest\n\nclass TestCheckout(unittest.TestCase):\n"
                              "    def test_load(self):\n        self.assertTrue(callable(payment.charge))\n"),
}


class Maintenance(unittest.TestCase):
    def records(self, sources):
        return {item["path"]:item for _,item in maintenance.collect(
            Project(Path.cwd(),snapshot=(sources, [])), language="en")}

    def test_decision_and_direct_paths_are_separate(self):
        row = self.records(SHOP)["payment.py"]
        self.assertEqual(row["imports"], ["ledger.py"])
        self.assertEqual(row["used_by"], ["app.py"])
        self.assertEqual(row["tests"], ["tests/test_checkout.py"])
        self.assertEqual(row["decision"]["symbol"], "charge")
        self.assertIn("together", row["decision"]["question"])
        self.assertNotIn("IMMEDIATE", json.dumps(row))
        self.assertNotIn("customer credit", json.dumps(row))

    def test_local_reason_without_path_is_not_a_link(self):
        explained = PAYMENTS.replace("    conn.execute", "    # Failure must roll back both writes together.\n    conn.execute")
        row = self.records(dict(SHOP, **{"payment.py": explained}))["payment.py"]
        self.assertFalse(row["local_reference"])
        self.assertNotIn("decision", row)
        documented = explained.replace("Post payments", "Called by app.py to post payments")
        row = self.records(dict(SHOP, **{"payment.py": documented}))["payment.py"]
        self.assertTrue(row["local_reference"])
        self.assertNotIn("key", row)

    def test_safety_and_boundaries(self):
        files = {"auto.py": "# DO NOT EDIT\n" + PAYMENTS, "weird\nfile.py": PAYMENTS,
                 "x.py": "def broken(\n", "simple.py": 'x = "BEGIN IMMEDIATE"\n',
                 "rate.py": "def rate(q): return q * 2\n",
                 "schedule.py": "def reserve(a,b,c,d):\n    if a < b + timedelta(minutes=d) and b < c: raise ValueError\n"}
        rows = self.records(files)
        self.assertEqual(set(rows), {"simple.py", "rate.py", "schedule.py"})
        self.assertNotIn("decision",rows["rate.py"])
        self.assertIn("interval",rows["schedule.py"]["decision"]["question"])

    def test_unchanged_debt_and_partial_read_are_quiet(self):
        current = Project(Path.cwd(),snapshot=(SHOP, []))
        with patch.object(maintenance,"integrated",return_value=True):
            with patch("baliza.review.baseline",return_value=([],current)):
                self.assertFalse(maintenance.suggestion(current,list(SHOP),"HEAD"))
            with patch("baliza.review.baseline",return_value=([],False)):
                self.assertFalse(maintenance.suggestion(current,list(SHOP),"HEAD"))
            partial = Project(Path.cwd(),snapshot=(SHOP, ["omitted.py"]))
            self.assertFalse(maintenance.suggestion(partial,list(SHOP),"HEAD"))

    def test_tests_have_priority(self):
        with patch.object(advice,"validation",return_value=["first"]), patch.object(
                maintenance,"suggestion",side_effect=AssertionError):
            self.assertEqual(advice.finish(None,None,None),["first"])


class Handoff(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        git(self.root,"init","-q","--template=")
        git(self.root,"config","core.autocrlf","false")
        (self.root/"app.py").write_bytes(b"# start\n")
        git(self.root,"add","app.py")
        git(self.root,"-c","core.hooksPath=unused","-c","user.name=Test",
            "-c","user.email=test@example.invalid","-c","commit.gpgsign=false","commit","-qm","start")
        self.ref = git(self.root,"rev-parse","HEAD").decode().strip()
        for file,data in SHOP.items():
            path = self.root/file
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data.encode())

    def run_cli(self,*args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            result = main(["--root",str(self.root),*args])
        self.assertEqual(result,0,(out.getvalue(),err.getvalue()))
        return json.loads(out.getvalue())

    def test_read_only_on_demand(self):
        result = self.run_cli("maintain","--file","payment.py","--language","en")
        row, = result["files"]
        self.assertNotIn("key",row)
        self.assertIn("together",row["decision"]["question"])
        self.assertFalse((self.root/".baliza").exists())
        self.assertEqual(self.run_cli("maintain","--changed","--limit","1")["total"],1)
        self.assertEqual(self.run_cli("maintain","--file","tests/test_checkout.py")["files"][0]["imports"],
                         ["payment.py"])
        self.assertFalse(maintenance.suggestion(Project(self.root,persist=False),list(SHOP),self.ref))

    def test_accepted_integration_suggests_once_then_stays_quiet(self):
        self.run_cli("preference","--answer","Sim")
        self.run_cli("integrate","--auto","--apply")
        args = ("--portable","test","--run","--",sys.executable,"-B","-m","unittest","discover","-s","tests")
        self.assertEqual(self.run_cli(*args)["tests"]["count"],1)
        def stop():
            return hook_runtime.event_result(self.root,self.ref,"Stop",
                dict(cwd=str(self.root),session_id="handoff",hook_event_name="Stop"),portable=True)
        msg = stop()
        self.assertEqual(set(msg),{"systemMessage"})
        self.assertIn("contexto_manutencao",msg["systemMessage"])
        self.assertLessEqual(len(msg["systemMessage"].encode()),300)
        self.assertEqual(stop(),{})
        row = self.run_cli("maintain","--changed","--keys")["files"][0]
        self.assertEqual(self.run_cli("dismiss","--session","other","--key",row["key"])["status"],"dismissed")
        self.assertIn(PAYMENTS.encode(),(self.root/"payment.py").read_bytes())
        self.assertIn(b"baliza:links[",(self.root/"payment.py").read_bytes())
        explained = PAYMENTS.replace("Post payments","Called by app.py to post payments").replace(
            "    conn.execute","    # Both writes must commit before credit becomes visible.\n    conn.execute")
        (self.root/"payment.py").write_bytes(explained.encode())
        self.assertEqual(self.run_cli(*args)["tests"]["count"],1)
        self.assertEqual(self.run_cli("maintain","--changed")["total"],0)
        self.assertEqual(stop(),{})
