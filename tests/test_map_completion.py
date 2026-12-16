"""Automatic map maintenance must remain silent and preserve manual edits."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import global_hook, integration, map_sync, portable, preference
from baliza.project_map import MAP


class MapCompletion(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = self.root / "engine.py"
        self.source.write_text("def quote(): return 4\n", encoding="utf8")
        self.map = self.root / MAP
        self.receipt = self.root / integration.RECEIPT
        self.event = dict(cwd=str(self.root), hook_event_name="Stop", session_id="main")

    def integrate(self):
        preference.update(self.root, answer="Yes")
        integration.initialize(self.root, language="en")

    def test_user_completion_updates_without_a_repository_or_index(self):
        self.integrate()
        for n, (client, event) in enumerate([
            ("codex", self.event), ("claude", self.event), ("native", self.event),
            ("cursor", dict(hook_event_name="stop", workspace_roots=[str(self.root)], status="completed")),
            ("vscode-stop", dict(cwd=str(self.root), sessionId="main")),
            ("vscode-stop", dict(self.event, hook_event_name="agentStop")),
        ]):
            with self.subTest(client=client):
                name = f"stock{n}.py"
                folder = self.root / f"pkg{n}"
                folder.mkdir()
                (folder / name).write_text(f"def stock{n}(): pass\n", encoding="utf8")
                self.assertEqual(global_hook.handle(client, event), {})
                self.assertIn(name, self.map.read_text(encoding="utf8"))
                self.assertFalse((self.root / ".baliza/index.sqlite").exists())

    def test_no_consent_receipt_or_completed_main_turn_means_no_scan(self):
        with patch("baliza.portable.read", side_effect=AssertionError("unexpected inventory")):
            self.assertEqual(global_hook.handle("codex", self.event), {})
            self.assertFalse((self.root / ".baliza").exists())
            preference.update(self.root, answer="Yes")
            self.assertEqual(global_hook.handle("codex", self.event), {})
        self.integrate()
        with patch("baliza.portable.read", side_effect=AssertionError("unexpected inventory")):
            self.assertEqual(global_hook.handle("codex", dict(self.event, agent_id="child")), {})
            self.assertEqual(global_hook.handle("cursor", dict(hook_event_name="stop",
                             workspace_roots=[str(self.root)], status="aborted")), {})
            self.assertEqual(global_hook.handle("vscode-stop", dict(self.event, hook_event_name="sessionStart")), {})
            preference.update(self.root, answer="Later")
            self.assertEqual(global_hook.handle("codex", self.event), {})

    def test_local_codex_stop_owns_the_refresh(self):
        self.integrate()
        group = {"hooks":[{"type":"command", "command":"local"}]}
        (self.root / ".codex").mkdir()
        (self.root / ".codex/hooks.json").write_text(json.dumps({"hooks":{"Stop":[group]}}))
        (self.root / ".baliza/install.json").write_text(json.dumps({"groups":{"Stop":group}}))
        with patch("baliza.hook_runtime.refresh_map") as refresh:
            self.assertEqual(global_hook.handle("codex", self.event), {})
            refresh.assert_not_called()
            (self.root / ".codex/hooks.json").write_text('{"hooks":{}}')
            self.assertEqual(global_hook.handle("codex", self.event), {})
            refresh.assert_called_once()

    def test_hash_avoids_reanalysis_and_detects_same_size_same_timestamp(self):
        self.integrate()
        original = self.source.stat()
        with patch("baliza.portable._facts", side_effect=AssertionError("redundant analysis")):
            self.source.touch()
            self.assertEqual(map_sync.automatic(self.root), "current")
        self.source.write_text("def taxes(): return 4\n", encoding="utf8")
        os.utime(self.source, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(map_sync.automatic(self.root), "updated")
        self.assertIn("taxes", self.map.read_text(encoding="utf8"))
        self.assertNotIn("quote", self.map.read_text(encoding="utf8"))

    def test_cache_reuses_unchanged_sources_and_ignore_updates_drop_private_paths(self):
        self.integrate()
        portable.Project(self.root, persist=True)
        private = self.root / "private"
        private.mkdir()
        (private / "ledger.py").write_text("def pricing(): pass\n")
        with patch("baliza.portable._facts", wraps=portable._facts) as analyze:
            self.assertEqual(map_sync.automatic(self.root), "updated")
            self.assertEqual([c.args[0] for c in analyze.call_args_list], ["private/ledger.py"])
        self.assertIn("ledger.py", self.map.read_text(encoding="utf8"))
        (self.root / ".gitignore").write_text("private/\n")
        self.assertEqual(map_sync.automatic(self.root), "updated")
        self.assertNotIn("ledger.py", self.map.read_text(encoding="utf8"))

    def test_migrate_old_receipt_once_and_keep_manual_edits(self):
        self.integrate()
        legacy = json.loads(self.receipt.read_bytes())
        legacy.pop("map_inputs")
        self.receipt.write_text(json.dumps(legacy))
        self.assertEqual(map_sync.automatic(self.root), "current")
        self.assertIn("map_inputs", json.loads(self.receipt.read_bytes()))
        before = self.receipt.read_bytes()
        self.map.write_bytes(b"hand-written")
        self.assertEqual(map_sync.automatic(self.root), "conflict")
        self.assertEqual(self.receipt.read_bytes(), before)
        self.assertEqual(self.map.read_bytes(), b"hand-written")

    def test_legacy_local_hook_cannot_read_new_receipt_keys(self):
        local = self.root / ".baliza/install.json"
        local.parent.mkdir()
        local.write_text('{"version":"1.4.0"}')
        self.integrate()
        self.assertNotIn("map_inputs", json.loads(self.receipt.read_bytes()))
        self.source.write_text("def taxes(): pass\n", encoding="utf8")
        self.assertEqual(map_sync.automatic(self.root, budget=0), "deferred")
        self.assertNotIn("taxes", self.map.read_text(encoding="utf8"))
        self.assertEqual(map_sync.automatic(self.root), "updated")
        self.assertNotIn("map_inputs", json.loads(self.receipt.read_bytes()))
        local.unlink()
        self.assertEqual(map_sync.automatic(self.root), "current")
        self.assertIn("map_inputs", json.loads(self.receipt.read_bytes()))
