import json
import subprocess
import sys
import unittest
import test_pilot as fixtures

def hook(p, **kw):
    event={"cwd":str(p.root),"hook_event_name":"Stop",**kw}
    return subprocess.run([sys.executable,str(fixtures.HOME/"adapters"/"codex_stop.py"),"--root",str(p.root)],
        cwd=fixtures.HOME,env=p.env,input=json.dumps(event),capture_output=True,text=True)

class HookComparison(unittest.TestCase):
    def setup_pilot(self):
        self.pilot=fixtures.Pilot("test_clean_baseline_and_characterization");self.pilot.setUp()
        self.addCleanup(self.pilot.doCleanups)

    def test_same_diff_with_and_without_the_hook(self):
        self.setup_pilot()
        p=self.pilot
        p.file("payments/checkout.py",
            'from orders.pricing import quote_order\n\ndef checkout(cents, units):\n    return {"cents": quote_order(cents, units)}\n')
        # Unchanged behavior passes, but the deterministic boundary is violated.
        self.assertEqual(p.character(), 0)
        r=hook(p);self.assertEqual(r.returncode,0,r.stderr)
        data=json.loads(r.stdout);self.assertEqual(data["decision"],"block")
        self.assertIn("interface_privada",data["reason"])
        self.assertEqual(json.loads(hook(p,stop_hook_active=True).stdout),{})
        self.assertEqual(json.loads(hook(p,cwd=str(p.root.parent)).stdout),{})

    def test_clean_diff_does_not_block(self):
        self.setup_pilot()
        self.assertEqual(json.loads(hook(self.pilot).stdout),{})

