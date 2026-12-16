"""Exercise generated personal hooks without loading either editor profile."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from isolated_profile import isolate_preferences
from baliza import editor_profiles, preference
from baliza.install import encoded


ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path(sys.executable)
SCRIPT = ROOT / "baliza/global_hook.py"
SHELL = shutil.which("pwsh") or shutil.which("powershell")


class Editors(unittest.TestCase):
    def test_targets_are_per_user(self):
        paths = editor_profiles.targets(ROOT, ROOT / "AppData/Roaming")
        self.assertEqual(paths, {"cursor": ROOT / ".cursor/hooks.json",
                                 "vscode": ROOT / ".copilot/hooks/baliza.json"})

    def test_new_configs_are_idempotent_and_reversible(self):
        for client, field in (("cursor", "command"), ("vscode", "powershell")):
            with self.subTest(client=client):
                raw = editor_profiles.patch(client, None, PYTHON, SCRIPT)
                config = json.loads(raw)
                self.assertEqual(config["version"], 1)
                hook, = config["hooks"]["sessionStart"]
                self.assertTrue(hook[field].endswith(" " + client))
                event = "agentStop" if client == "vscode" else "stop"
                stop, = config["hooks"][event]
                self.assertTrue(stop[field].endswith(" vscode-stop" if client == "vscode" else " cursor"))
                del config["hooks"][event]
                legacy = encoded(config)
                self.assertEqual(editor_profiles.patch(client, legacy, PYTHON, SCRIPT), raw)
                self.assertEqual(editor_profiles.patch(client, legacy, PYTHON, SCRIPT, owned=False), legacy)
                self.assertEqual(editor_profiles.patch(client, raw, PYTHON, SCRIPT), raw)
                self.assertIsNone(editor_profiles.patch(client, raw, PYTHON, SCRIPT, remove=True))
                self.assertIsNone(editor_profiles.patch(client, None, PYTHON, SCRIPT, remove=True))

    def test_keep_foreign_hooks_and_later_changes(self):
        original = {"version": 1, "hooks": {"sessionStart": [{"command": "first"}]}}
        raw = editor_profiles.patch("cursor", encoded(original), PYTHON, SCRIPT)
        data = json.loads(raw)
        data["hooks"]["sessionStart"].append({"command": "last"})
        data["hooks"]["stop"].append({"command": "audit"})
        changed = json.dumps(data).encode()
        self.assertEqual(editor_profiles.patch("cursor", changed, PYTHON, SCRIPT), changed)
        restored = editor_profiles.patch("cursor", changed, PYTHON, SCRIPT, remove=True)
        self.assertEqual(json.loads(restored)["hooks"],
                         {"sessionStart": [{"command": "first"}, {"command": "last"}],
                          "stop": [{"command": "audit"}]})
        self.assertEqual(editor_profiles.patch("cursor", restored, PYTHON, SCRIPT, remove=True), restored)

    def test_cursor_accepts_empty_files_with_valid_json(self):
        for raw in (b"{}", b'{"hooks":{}}', b'{"version":1,"hooks":{}}'):
            with self.subTest(raw=raw):
                self.assertEqual(editor_profiles.patch("cursor", raw, PYTHON, SCRIPT, remove=True), raw)
                configured = editor_profiles.patch("cursor", raw, PYTHON, SCRIPT)
                self.assertEqual(configured, editor_profiles.patch("cursor", None, PYTHON, SCRIPT))

    def test_conflicts_are_not_overwritten(self):
        for raw in (b'[]', b'{"version":1,"hooks":{},"hooks":{}}', b'{"version":2,"hooks":{}}',
                    b'{"version":1,"hooks":{"sessionStart":["x"]}}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                editor_profiles.patch("cursor", raw, PYTHON, SCRIPT)
        with self.assertRaises(ValueError):
            editor_profiles.patch("vscode", b'{"version":1,"hooks":{}}', PYTHON, SCRIPT)
        for client in ("cursor", "vscode"):
            data = json.loads(editor_profiles.patch(client, None, PYTHON, SCRIPT))
            entries = data["hooks"]["sessionStart"]
            for remove in (False, True):
                for invalid in ([*entries, *entries], [dict(entries[0], changed=True)]):
                    data["hooks"]["sessionStart"] = invalid
                    with self.subTest(client=client, remove=remove), self.assertRaises(ValueError):
                        editor_profiles.patch(client, encoded(data), PYTHON, SCRIPT, remove=remove)

    @unittest.skipUnless(SHELL, "PowerShell indisponível")
    def test_powershell_delivers_context_for_only_the_active_project(self):
        isolate_preferences(self)
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=build, prefix="Teste d'água & $x ") as tmp:
            folder = Path(tmp).resolve()
            launcher = folder / "global_hook.py"
            launcher.write_text(f"import runpy\nrunpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n",
                                encoding="utf8")
            for client, event, output in (
                ("cursor", dict(hook_event_name="sessionStart", workspace_roots=[str(folder/"cursor")],
                                session_id="a", is_background_agent=False), "additional_context"),
                ("vscode", dict(cwd=str(folder/"vscode"), sessionId="b", source="new"), "additionalContext"),
            ):
                with self.subTest(client=client):
                    project = folder / client
                    project.mkdir()
                    config = json.loads(editor_profiles.patch(client, None, PYTHON, launcher))
                    hook, = config["hooks"]["sessionStart"]
                    cmd = hook["command" if client == "cursor" else "powershell"]
                    def invoke():
                        result = subprocess.run(
                            [SHELL, "-NoProfile", "-NonInteractive", "-Command", "$env:HOOK_EVENT | " + cmd],
                            cwd=folder, env={**os.environ, "HOOK_EVENT":json.dumps(event)},
                            check=True, capture_output=True, timeout=15)
                        return json.loads(result.stdout)
                    self.assertEqual(invoke(), {output: preference.integration_prompt(project)})
                    self.assertEqual(list(project.iterdir()), [])
                    preference.update(project, answer="Depois")
                    self.assertEqual(invoke(), {})
