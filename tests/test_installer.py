import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza.install import windows_command

HOME=Path(__file__).resolve().parents[1]
OLD=b'{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo untouched"}]}]},"description":"Foreign"}\n'

class Installer(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        self.tmp=tempfile.TemporaryDirectory(prefix="baliza fixture ")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"clone"
        shutil.copytree(HOME/"example",self.root,ignore=shutil.ignore_patterns("__pycache__"))
        self.env={**os.environ,"GIT_AUTHOR_NAME":"Fixture","GIT_AUTHOR_EMAIL":"fixture@example.invalid",
            "GIT_COMMITTER_NAME":"Fixture","GIT_COMMITTER_EMAIL":"fixture@example.invalid","PYTHONDONTWRITEBYTECODE":"1"}
        self.git("init","-q")
        self.git("add",".")
        self.git("commit","-qm","baseline")
        self.hooks=self.root/".codex/hooks.json"
        self.hooks.parent.mkdir()
        self.hooks.write_bytes(OLD)
        self.marker=self.root/".baliza/install.json"

    def run_ok(self, argv, expect=0, **kw):
        r=subprocess.run(argv,env=self.env,capture_output=True,text=True,**kw)
        self.assertEqual(r.returncode,expect,(r.stdout,r.stderr))
        return r.stdout or r.stderr

    def git(self,*args):
        return self.run_ok(["git","-C",str(self.root),*args]).strip()

    def cli(self,*args,expect=0):
        return json.loads(self.run_ok([sys.executable,"-B","-m","baliza","--root",str(self.root),*args],cwd=HOME,expect=expect))

    def hook(self,name,tool="Bash",**fields):
        state=json.loads(self.marker.read_bytes())
        group=state["groups"][name]
        self.assertIn(group,json.loads(self.hooks.read_bytes())["hooks"][name])
        cmd=group["hooks"][0]["command"]
        event={"hook_event_name":name,"cwd":str(self.root/"payments"),"tool_name":tool,
               "transcript_path":"/does-not-exist","tool_input":{"command":"never executed"},**fields}
        return json.loads(self.run_ok(cmd,shell=True,cwd=self.root/"payments",input=json.dumps(event)))

    def test_preview_idempotence_doctor_and_restore_original(self):
        self.assertEqual(self.cli("install","--dry-run")["action"],"plan")
        self.assertEqual(self.hooks.read_bytes(),OLD)
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.cli("doctor",expect=1)["installed"],False)
        self.assertEqual(self.cli("install","--apply")["action"],"installed")
        patched=self.hooks.read_bytes()
        self.assertIn(json.loads(OLD)["hooks"]["Stop"][0],json.loads(patched)["hooks"]["Stop"])
        self.assertTrue((self.root/".agents/skills/baliza/SKILL.md").is_file())
        self.assertEqual(self.cli("install","--apply")["action"],"unchanged")
        self.assertEqual(self.hooks.read_bytes(),patched)
        self.assertTrue(self.cli("doctor")["installed"])
        self.assertEqual(self.cli("uninstall","--dry-run")["action"],"plan-uninstall")
        self.assertEqual(self.hooks.read_bytes(),patched)
        self.assertEqual(self.cli("uninstall","--apply")["action"],"removed")
        self.assertEqual(self.hooks.read_bytes(),OLD)
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.root/".agents/skills/baliza/SKILL.md").exists())

    def test_preserves_unrelated_changes_after_install(self):
        self.cli("install","--apply")
        cfg=json.loads(self.hooks.read_bytes())
        cfg["hooks"]["Stop"].append({"hooks":[{"type":"command","command":"echo new foreign"}]})
        cfg["description"]="edited"
        self.hooks.write_text(json.dumps(cfg))
        self.cli("uninstall","--apply")
        after=json.loads(self.hooks.read_bytes())
        self.assertEqual(after["description"],"edited")
        self.assertEqual(len(after["hooks"]["Stop"]),2)

    def test_refuses_managed_edits_and_unowned_files(self):
        skill=self.root/".agents/skills/baliza/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("not managed")
        self.assertIn("não gerenciado",self.cli("install","--apply",expect=2)["error"])
        self.assertFalse(self.marker.exists());self.assertEqual(self.hooks.read_bytes(),OLD)
        skill.unlink(); self.cli("install","--apply")
        skill.write_text("edited by human")
        self.assertIn(".agents/skills/baliza/SKILL.md",self.cli("doctor",expect=1)["changed_files"])
        self.assertIn("preservados",self.cli("uninstall","--apply",expect=2)["error"])
        self.assertEqual(skill.read_text(),"edited by human")

    def test_malformed_and_inline_preserved(self):
        invalid=b'{"hooks": [],"hooks": {}}'
        self.hooks.write_bytes(invalid)
        self.cli("install","--apply",expect=2)
        self.assertEqual(self.hooks.read_bytes(),invalid)
        self.hooks.write_bytes(OLD)
        (self.hooks.parent/"config.toml").write_text("[[hooks.Stop]]\n")
        self.assertIn("config.toml",self.cli("install","--apply",expect=2)["error"])
        self.assertEqual(self.hooks.read_bytes(),OLD)

    def test_windows_launcher_never_embeds_user_paths_as_shell_syntax(self):
        args=["C:/Users/One Two/Python/python.exe","-B","C:/spaces & %TEMP%/hook.py","--root","C:/á $(&"]
        with patch("baliza.install.shutil.which",return_value=None):
            got=windows_command(args)
        self.assertTrue(got.startswith("python -B -I -S -c "))
        self.assertNotIn("%TEMP%",got)
        self.assertNotIn("&",got)
        packed=got.split("b64decode('")[1].split("'")[0]
        self.assertEqual(json.loads(base64.b64decode(packed)),args[2:])

    def test_demo_creates_a_clean_seed_and_scoped_install(self):
        # Keep the demo in this fixture. TemporaryDirectory also cleans read-only Git objects.
        self.env.update(TMPDIR=self.tmp.name, TEMP=self.tmp.name, TMP=self.tmp.name)
        demo=self.cli("demo")
        demo_root=Path(demo["directory"])
        self.assertTrue(demo_root.resolve().is_relative_to(Path(self.tmp.name).resolve()))
        self.assertNotEqual(demo_root,self.root)
        self.assertEqual(self.hooks.read_bytes(),OLD)
        self.assertTrue((demo_root/".codex/hooks.json").is_file())
        self.assertEqual(demo["doctor"]["hook_mismatch"],[])

    @unittest.skipUnless(shutil.which("node"), "Node indisponível")
    def test_search_loop_in_both_generated_adapters(self):
        for agent in ("opencode","harness"):
            self.cli("bundle","--agent",agent,"--output",str(self.root.parent/agent))
        self.run_ok(["node",str(HOME/"tests/search_loop.mjs")],cwd=self.root,timeout=30)
        self.run_ok(["node",str(HOME/"tests/terminal_loop.mjs")],cwd=self.root,timeout=30)

    @unittest.skipUnless(shutil.which("node"), "Node indisponível")
    def test_first_turn_and_shared_consent_in_both_bundles(self):
        for agent in ("opencode","harness"):
            self.cli("bundle","--agent",agent,"--output",str(self.root.parent/agent))
        self.run_ok(["node",str(HOME/"tests/agent_start.mjs"),sys.executable,str(HOME)],
                    cwd=self.root,timeout=60)
        self.assertFalse((self.root/".baliza/integration/last.json").exists())
        self.run_ok(["node",str(HOME/"tests/agent_choices.mjs"),sys.executable,str(HOME)],
                    cwd=self.root,timeout=60)

    @unittest.skipUnless(shutil.which("node"), "Node indisponível")
    def test_bundles_run_real_checker_through_simulated_hosts(self):
        output=Path(self.tmp.name)
        programs={
            "opencode": """
import {Baliza} from './index.mjs';
const h=await Baliza({directory:process.cwd()});
const out={output:'original'};
await h['tool.execute.after']({tool:'bash'},out);
console.log(out.output);
""",
            "harness": """
import {apply} from './index.mjs';
const handlers={};
const cwd=process.cwd(), session={id:'fixture'};
apply({workingDirectory:{get:()=>cwd},on:(name,fn)=>handlers[name]=fn},{enabled:true});
handlers['session/event'](session,{type:'tool/result',payload:'discarded'});
const out=await handlers['agent/pre-step']({agent:{session}},async()=>({kind:'enter',messages:[]}));
console.log(out.messages[0]?.content[0]?.text ?? 'no notice');
"""
        }
        for agent,program in programs.items():
            with self.subTest(agent=agent):
                bundle=output/agent
                made=self.cli("bundle","--agent",agent,"--output",str(bundle))
                self.assertFalse(made["activated"])
                self.assertEqual(self.hooks.read_bytes(),OLD)
                self.assertFalse(self.marker.exists())
                self.cli("bundle","--agent",agent,"--output",str(bundle),expect=2)
                f=bundle/"smoke-test.mjs"
                f.write_text(program,encoding="utf-8")
                target=self.root/"payments/fixture_edge.py"
                target.write_text("from orders.pricing import quote_order\n")
                red=self.run_ok(["node",str(f)],cwd=self.root)
                self.assertIn("interface_privada",red)
                target.write_text("from orders import quote_order\n")
                green=self.run_ok(["node",str(f)],cwd=self.root)
                self.assertNotIn("interface_privada",green)
                self.assertIn("original" if agent=="opencode" else "no notice",green)
                outside=self.run_ok(["node",str(f)],cwd=output)
                self.assertNotIn("interface_privada",outside)

    def test_installed_hook_feedback_for_edit_shell_and_stop(self):
        self.cli("install","--apply")
        self.assertIn("skill baliza",self.hook("SessionStart")["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.hook("PostToolUse"),{})
        source=self.root/"payments/fixture_edge.py"
        source.write_text("from orders.pricing import quote_order\n")
        edit=self.hook("PostToolUse","apply_patch")
        self.assertIn("interface_privada",edit["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("decision",edit)
        self.assertTrue(source.exists())
        self.git("add","payments/fixture_edge.py")
        self.git("commit","-qm","record the bad edge")
        self.assertEqual(self.hook("PostToolUse","Bash"),{})
        self.assertEqual(self.hook("Stop")["decision"],"block")
        self.assertIn("pendência permanece",self.hook("Stop",stop_hook_active=True)["systemMessage"])
        self.assertEqual(self.hook("PostToolUse",cwd=str(self.root.parent)),{})
        source.write_text("from orders import quote_order\n")
        self.assertEqual(self.hook("PostToolUse"),{})
        self.assertIn("Testes: não verificados",self.hook("Stop")["systemMessage"])
        record=self.cli("doctor")["last_stop"]
        self.assertEqual(record["architecture"]["status"],"aprovado")
        self.assertEqual(record["tests"]["status"],"nao_verificado")
        self.assertEqual(record["previous"]["architecture"]["status"],"violacao")
