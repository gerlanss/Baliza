"""Verify the global startup hook without touching real user profiles."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from baliza.chat_profiles import patch, targets


class UserHooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.python = Path(sys.executable)
        self.script = self.home / "nova pasta & café/baliza/global_hook.py"

    def edit(self, client, before, remove=False, **opts):
        return patch(client, before, self.python, self.script, remove=remove, **opts)

    def test_default_locations_and_repeated_install(self):
        self.assertEqual(targets(self.home), {
            "codex":self.home/".codex/hooks.json", "claude":self.home/".claude/settings.json"})
        for client in targets(self.home):
            data = self.edit(client, None)
            self.assertEqual(self.edit(client, data), data)
            self.assertIsNone(self.edit(client, data, remove=True))
            self.assertIsNone(self.edit(client, None, remove=True))
            root = json.loads(data)
            self.assertEqual(set(root), {"hooks"})
            self.assertEqual(set(root["hooks"]), {"SessionStart", "Stop"})
            stop, = root["hooks"]["Stop"]
            self.assertNotIn("matcher", stop)
            group, = root["hooks"]["SessionStart"]
            self.assertEqual(group["matcher"], "startup")
            handler, = group["hooks"]
            self.assertEqual(handler["type"], "command")
            self.assertIn("-B -I -S", handler["command"])
            self.assertIn(self.script.as_posix(), handler["command"])
            self.assertIn(client, handler["command"])
            self.assertEqual(stop["hooks"][0]["command"], handler["command"])
            self.assertNotIn("args", handler)  # Older Claude clients ignore args.
            if client == "codex" and os.name == "nt":
                self.assertEqual(handler["commandWindows"], handler["command"])

    def test_preserve_foreign_hook_and_settings_bytes(self):
        for client in targets(self.home):
            for text in (
                '{"unrelated":1.234567890123456789e-16,"note":"hooks\\\\name"}',
                '{"foo":{"hooks":1},"hooks":{"Stop":[]},"after":false}',
                '{ "hooks": { "SessionStart": [{"hooks":[{"command":"user","type":"command"}]}] }}',
                '\ufeff{\r\n\t"hooks": { "Other":null },\r\n\t"label":"ação"\r\n}\r\n',
                '{"other": [1,2], "\\u0068ooks": {"UserPromptSubmit": []}}',
            ):
                with self.subTest(client=client, original=text):
                    old = text.encode()
                    data = self.edit(client, old)
                    self.assertEqual(self.edit(client, data), data)
                    keep = json.loads(old).get("hooks", {}).get("Stop") == []
                    self.assertEqual(self.edit(client, data, remove=True, keep_empty=keep), old)
                    self.assertEqual(self.edit(client, old, remove=True), old)
                    self.assertIn("SessionStart", json.loads(data)["hooks"])

    def test_upgrade_preserves_custom_stop_and_does_not_adopt_unowned_hooks(self):
        for client in targets(self.home):
            group = json.loads(self.edit(client, None))["hooks"]["SessionStart"][0]
            foreign = {"hooks":[{"type":"command","command":"echo test"}]}
            old = json.dumps({"hooks":{"SessionStart":[group], "Stop":[foreign]}}).encode()
            self.assertEqual(self.edit(client, old, owned=False), old)
            current = self.edit(client, old)
            self.assertEqual(len(json.loads(current)["hooks"]["Stop"]), 2)
            self.assertEqual(json.loads(self.edit(client, current, remove=True)), {"hooks":{"Stop":[foreign]}})
            conf = json.loads(current)
            for hook in conf["hooks"]["Stop"]:
                if hook != foreign:
                    hook["hooks"][0]["timeout"] = 91
            for remove in (True, False):
                with self.assertRaises(ValueError):
                    self.edit(client, json.dumps(conf).encode(), remove=remove)

    def test_preserve_user_edits_after_registration(self):
        for client in targets(self.home):
            conf = json.loads(self.edit(client, b'{"hooks":{}}'))
            own = conf["hooks"]["SessionStart"].pop()
            foreign = {"hooks":[{"type":"command", "command":"echo test"}]}
            conf["hooks"]["SessionStart"] = [foreign, own]
            conf["changed"] = True
            clean = self.edit(client, json.dumps(conf).encode(), remove=True)
            self.assertEqual(json.loads(clean), {"hooks":{"SessionStart":[foreign]}, "changed":True})

    def test_ambiguous_edited_or_relocated_entry_is_never_overwritten(self):
        for client in targets(self.home):
            own = json.loads(self.edit(client, None))["hooks"]["SessionStart"][0]
            modified = {**own,"matcher":"resume"}
            for hooks in ({"SessionStart":[own,own]}, {"SessionStart":[modified]}, {"Stop":[own]}):
                for remove in (True, False):
                    with self.assertRaises(ValueError):
                        self.edit(client, json.dumps({"hooks":hooks}).encode(), remove=remove)

    def test_invalid_json_disabled_and_unsafe_paths_fail_closed(self):
        for client in targets(self.home):
            for bad in (b'[]',b'{"hooks":1}', b'{"hooks":{},"hooks":{}}', b'{"hooks":{"SessionStart":{}}}',
                        b'{"hooks":{"SessionStart":[null]}}', b'{"disableAllHooks":true}', b'\x00', b'\xff'):
                with self.assertRaises(ValueError):
                    self.edit(client,bad)
            with self.assertRaises(ValueError):
                patch(client, None, self.python, Path("relative.py"))
            if os.name == "nt":
                with self.assertRaises(ValueError):
                    patch(client, None, self.python, self.home / "$SECRET/bad.py")

    def test_startup_command_forwards_stdin_and_explicit_client(self):
        self.script.parent.mkdir(parents=True)
        self.script.write_text(
            "import json,sys\nprint(json.dumps([sys.argv[1:], json.load(sys.stdin)['source']]))\n",
            encoding="utf8")
        for client in targets(self.home):
            group = json.loads(self.edit(client, None))["hooks"]["SessionStart"][0]
            command = group["hooks"][0]["command"]
            shells = [["sh","-c",command]]
            if os.name == "nt":
                shells = [f'"{os.environ["COMSPEC"]}" /d /c "{command}"']
                if shutil.which("powershell"):
                    shells.append(["powershell","-NoProfile","-NonInteractive","-Command",command])
            for shell in shells:
                result = subprocess.run(shell, input=b'{"source":"startup"}', cwd=self.home,
                                        capture_output=True, timeout=10, check=True)
                self.assertEqual(json.loads(result.stdout), [[client],"startup"])
