"""Exercise Windows profile setup without access to the operator's settings."""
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
from baliza import __version__, global_hook, preference, profiles, user_install


class Registry:
    value = ("existing", 1)

    def read(self):
        return self.value

    def replace(self, before, after):
        assert self.value == before
        self.value = after


class GlobalInstall(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp = tempfile.TemporaryDirectory(prefix="perfil local ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.profile = self.base / "user"
        self.home = self.base / "Programs/Baliza"
        self.roots = self.profile, self.profile / "AppData/Roaming"
        self.registry = Registry()
        self.enterContext(patch("shutil.which", return_value=None))
        for d in (".cursor", ".copilot", ".codex", ".claude", ".config/opencode", ".dsh"):
            (self.profile/d).mkdir(parents=True)
        self.codex = self.profile/".codex/hooks.json"
        self.claude = self.profile/".claude/settings.json"
        self.oc = self.profile/".config/opencode/plugins/baliza.js"
        self.codex.write_bytes(b'{"hooks":{}}\r\n')
        self.claude.write_bytes(b'{"env":{"keep":"private-test-value"}}\n')
        self.project = self.base/"Pasta vazia"
        self.project.mkdir()

    def manage(self, command="install", apply=True):
        return user_install.manage(command, apply, self.home, self.registry, roots=self.roots)

    def snapshot(self):
        return {p.relative_to(self.base):p.read_bytes() for p in self.base.rglob("*") if p.is_file()}

    def test_preview_install_refresh_remove_and_preserve_other_changes(self):
        before = self.snapshot()
        plan = self.manage(apply=False)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(set(plan["plugins"]), {"harness:desktop","harness:headless","harness:web",
                                               "opencode","codex","claude","cursor","vscode",
                                               "skill:agents","skill:claude","skill:copilot"})
        self.assertEqual(self.manage()["action"], "installed")
        self.assertNotIn(b"private-test-value", (self.home/user_install.RECEIPT).read_bytes())
        self.assertIn(b"native/opencode.mjs", self.oc.read_bytes())
        self.assertEqual(self.manage()["action"], "unchanged")
        self.assertTrue(self.manage("doctor")["ok"])
        self.oc.unlink()
        self.assertFalse(self.manage("doctor")["ok"])
        self.assertEqual(self.manage()["action"], "updated")
        self.assertTrue(self.oc.is_file())
        user = json.loads(self.claude.read_bytes())
        user["other"] = True
        self.claude.write_text(json.dumps(user), encoding="utf8")
        self.assertTrue(self.manage("doctor")["ok"])
        self.assertEqual(self.manage("uninstall")["action"], "removed")
        self.assertEqual(json.loads(self.codex.read_bytes()), {"hooks":{}})
        self.assertEqual(json.loads(self.claude.read_bytes()), {"env":{"keep":"private-test-value"},"other":True})
        self.assertFalse(self.oc.exists())
        self.assertEqual(set(self.snapshot()), set(before))
        self.assertEqual(self.registry.read(), ("existing", 1))

    def test_upgrade_adds_completion_and_keeps_an_empty_stop_list_on_uninstall(self):
        initial = b'{"name":"untouched", "hooks":{"Stop":[]}}'
        self.codex.write_bytes(initial)
        self.manage()
        # Model a startup-only user profile with an existing Baliza receipt.
        config = json.loads(self.codex.read_bytes())
        del config["hooks"]["Stop"]
        self.codex.write_text(json.dumps(config), encoding="utf8")
        self.assertFalse(self.manage("doctor")["ok"])
        self.assertEqual(self.manage()["action"], "updated")
        self.assertEqual(len(json.loads(self.codex.read_bytes())["hooks"]["Stop"]), 1)
        self.manage("uninstall")
        self.assertEqual(json.loads(self.codex.read_bytes()), json.loads(initial))

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_native_map_completion_on_disposable_integrated_project(self):
        self.manage()
        from baliza.integration import initialize
        preference.update(self.project, answer="Yes")
        initialize(self.project, language="en")
        script = Path(__file__).with_name("agent_map.mjs")
        subprocess.run(["node", str(script), str(self.home/"app/baliza/native")],
                       cwd=self.project, check=True, timeout=30)

    def test_global_skill_upgrade_and_uninstall(self):
        shared = self.profile/".agents/skills/baliza/SKILL.md"
        claude = self.profile/".claude/skills/baliza/SKILL.md"
        copilot = self.profile/".copilot/skills/baliza/SKILL.md"
        replacement = self.base/"next-skill.md"
        replacement.write_bytes(b"---\nname: baliza\n---\nNew skill\n")
        self.manage()
        self.assertTrue(all(p.is_file() for p in (shared, claude, copilot)))
        with patch("baliza.install.SOURCE_SKILL", replacement):
            preview = self.manage(apply=False)
            self.assertEqual(preview["plugins"]["skill:agents"], "register")
            self.assertNotEqual(shared.read_bytes(), replacement.read_bytes())
            self.manage()
            self.assertEqual(shared.read_bytes(), replacement.read_bytes())
            self.assertEqual(self.manage()["action"], "unchanged")
        self.manage("uninstall")
        self.assertTrue(all(not p.exists() for p in (shared, claude, copilot)))

    def test_foreign_and_edited_skills_are_preserved(self):
        shared = self.profile/".agents/skills/baliza/SKILL.md"
        shared.parent.mkdir(parents=True)
        shared.write_bytes(b"foreign")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.manage()
        self.assertEqual(before, self.snapshot())
        shared.unlink()
        self.manage()
        shared.write_bytes(b"manual change")
        before = self.snapshot()
        self.assertEqual(self.manage("doctor")["plugins"]["skill:agents"], "conflict")
        with self.assertRaises(ValueError):
            self.manage("uninstall")
        self.assertEqual(before, self.snapshot())

    def test_skill_write_failure_rolls_back_already_written_profiles(self):
        before = self.snapshot()
        shared = self.profile/".agents/skills/baliza/SKILL.md"
        claude = self.profile/".claude/skills/baliza/SKILL.md"
        real = profiles.atomic
        def write(path, blob):
            if path == claude:
                self.assertTrue(shared.is_file())
                raise PermissionError("locked")
            return real(path, blob)
        with patch.object(profiles, "atomic", side_effect=write), self.assertRaises(PermissionError):
            self.manage()
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.registry.read(), ("existing", 1))

    def test_conflict_with_user_file_prevents_partial_install(self):
        self.oc.parent.mkdir()
        self.oc.write_bytes(b"unrelated plugin")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.manage()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.manage("doctor")["plugins"]["opencode"], "conflict")

    def test_drift_blocks_uninstall_and_preserves_modified_plugin(self):
        self.manage()
        self.oc.write_bytes(b"edited registration")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.manage("uninstall")
        self.assertEqual(self.snapshot(), before)

    def test_write_error_rolls_back_program_and_profiles(self):
        before = self.snapshot()
        real = profiles.atomic
        def write(path, blob):
            if path == self.oc:
                raise PermissionError("locked")
            return real(path, blob)
        with patch.object(profiles, "atomic", side_effect=write), self.assertRaises(PermissionError):
            self.manage()
        self.assertEqual(self.snapshot(), before)

    def test_registry_errors_roll_back_install_and_uninstall(self):
        for command in ("install", "uninstall"):
            if command == "uninstall":
                self.manage()
            before = self.snapshot()
            with patch.object(self.registry, "replace", side_effect=OSError("locked")), self.assertRaises(OSError):
                self.manage(command)
            self.assertEqual(self.snapshot(), before)

    def test_simultaneous_settings_edit_is_preserved(self):
        _, _, changes = profiles.plan("install", self.home, self.roots, {})
        self.codex.write_text('{"new":true}')
        before = self.snapshot()
        with self.assertRaises(ValueError):
            profiles.write(changes)
        self.assertEqual(self.snapshot(), before)

    def test_installed_hook_scopes_to_empty_workspaces_without_git(self):
        self.manage()
        hook = self.home/"app/baliza/global_hook.py"
        def run(client, folder):
            event = dict(hook_event_name="SessionStart",source="startup",cwd=str(folder),
                         session_id="main",user_prompt="Sim",transcript_path="never read")
            res = subprocess.run([sys.executable, "-B","-I","-S",str(hook),client],
                                 input=json.dumps(event).encode(), cwd=self.base, capture_output=True,check=True)
            return json.loads(res.stdout)
        for client in ("codex", "claude", "native"):
            self.assertIn("Would you like to integrate", run(client,self.project)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(list(self.project.iterdir()), [])
        preference.update(self.project,answer="Depois")
        for client in ("codex","claude","native"):
            self.assertEqual(run(client,self.project), {})
            self.assertIn("hookSpecificOutput",run(client,self.base))

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_integrated_session_gets_a_path_hint_without_a_second_offer(self):
        self.manage()
        hook = self.home/"app/baliza/global_hook.py"
        from baliza.onboarding import decide
        decide(self.project, "Sim")
        event = dict(hook_event_name="SessionStart",source="startup",cwd=str(self.project))
        output = subprocess.run([sys.executable,"-B","-I","-S",str(hook),"codex"],
                                input=json.dumps(event).encode(),capture_output=True,check=True,timeout=20)
        text = json.loads(output.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(str(self.home/"bin/baliza.cmd"),text)
        self.assertNotIn("Would you like to integrate",text)

    def test_no_assumed_workspace_or_prompt_on_resume(self):
        event = dict(hook_event_name="SessionStart",source="startup",cwd=str(self.project))
        for override in [dict(source="resume"),dict(cwd="."),dict(cwd=None),dict(agent_id="child")]:
            self.assertEqual(global_hook.handle("codex", {**event, **override}), {})
        cursor = dict(hook_event_name="sessionStart",workspace_roots=[str(self.base),str(self.project)])
        self.assertEqual(global_hook.handle("cursor",cursor),{})
        if os.name == "nt":
            cursor["workspace_roots"] = ["/"+self.project.as_posix()]
            self.assertIn("additional_context", global_hook.handle("cursor",cursor))
        self.assertFalse(list(self.project.iterdir()))

    def test_existing_codex_startup_takes_priority(self):
        group = {"hooks":[{"type":"command","command":"project"}]}
        for name, data in ((".baliza/install.json",{"groups":{"SessionStart":group}}),
                           (".codex/hooks.json",{"hooks":{"SessionStart":[group]}})):
            file = self.project / name
            file.parent.mkdir()
            file.write_text(json.dumps(data))
        event = dict(hook_event_name="SessionStart",source="startup",cwd=str(self.project))
        self.assertEqual(global_hook.handle("codex", event), {})
        self.assertIn("hookSpecificOutput",global_hook.handle("claude", event))

    def test_legacy_claude_args_cannot_suppress_a_working_user_hook(self):
        folder = self.project / ".claude"
        folder.mkdir()
        old = {"command": "python", "args": ["runtime/baliza/claude.py", "--startup"]}
        (folder/"settings.local.json").write_text(json.dumps(
            {"hooks":{"SessionStart":[{"hooks":[old]}]}}))
        event = dict(hook_event_name="SessionStart",source="startup",cwd=str(self.project))
        self.assertIn("hookSpecificOutput",global_hook.handle("claude", event))

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_global_node_adapter_without_git_and_shared_choice(self):
        self.manage()
        script = """
import {integrationPrompt,inspect} from './bridge.mjs';
import assert from 'node:assert/strict';
const [other,empty] = process.argv.slice(1);
assert.equal(await integrationPrompt(other),'');
assert.match(await integrationPrompt(empty),/Would you like to integrate Baliza/);
assert.equal(await inspect(empty,'test'),'');
"""
        preference.update(self.base,answer="Não")
        subprocess.run(["node","--input-type=module","-e",script,str(self.base),str(self.project)],
                       cwd=self.home/"app/baliza/native",check=True,timeout=20)
        self.assertEqual(list(self.project.iterdir()), [])

    @unittest.skipUnless(os.name == "nt" and shutil.which("node"), "Windows e Node necessários")
    def test_missing_cli_is_recovered_without_search_or_path(self):
        self.home = self.base/"pasta d'água"/"Baliza"
        for name, data in user_install.payload().items():
            target = self.home/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        source = Path(__file__).with_name("cli_fallback.mjs")
        subprocess.run(["node",str(source),str(self.home/"app/baliza/native"),str(self.project)],
                       check=True,timeout=30)
        launcher = self.home/"bin/baliza.cmd"
        # Run the literal PowerShell form with the launcher absent from PATH.
        env = {**os.environ, "PATH": os.environ.get("SystemRoot", "C:\\Windows") + "\\System32"}
        command = "& '" + str(launcher).replace("'", "''") + "' --version"
        out = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                             cwd=self.project,env=env,capture_output=True,text=True,check=True,timeout=30)
        self.assertIn("baliza " + __version__,out.stdout)
