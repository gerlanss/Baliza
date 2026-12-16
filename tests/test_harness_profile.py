"""Harness registration works without loading or executing user YAML."""
from pathlib import Path
import tempfile
import unittest

from baliza.harness_profile import patch, targets


class HarnessProfile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / ".dsh"
        self.path = self.home / "profiles/desktop/cordis.patch.yml"
        self.plugin = self.home.parent / "Aplicação do usuário" / "harness.mjs"

    def test_first_boot_and_existing_profiles(self):
        def names():
            return {path.parent.name for path in targets(self.home, self.plugin)}
        self.assertEqual(names(), {"desktop", "web", "headless"})
        self.assertFalse(self.home.exists())
        profiles = self.home / "profiles"
        (profiles / "custom").mkdir(parents=True)
        (profiles / "custom/package.json").write_text('{"dsh":{"profile":{}}}')
        (profiles / "custom/cordis.yml").write_text("[]\n")
        (profiles / "scratch").mkdir()
        (profiles / "scratch/package.json").write_text("{}")
        self.assertEqual(names(), {"desktop", "web", "headless", "custom"})
        self.assertFalse(self.path.exists())

    def test_exact_round_trip_and_reinstall(self):
        for data in (None, b"", b"[]", b"# template\n[]\n",
                     b"\xef\xbb\xbf# template\r\n[] # preserved\r\n",
                     b"# overrides\n- id: existing\n  config:\n    enabled: !!js true"):
            with self.subTest(data=data):
                installed = patch(self.path, data, self.plugin)
                self.assertEqual(installed.count(self.plugin.as_uri().encode()), 1)
                self.assertIn(b"enabled: true", installed)
                self.assertEqual(patch(self.path, installed, self.plugin), installed)
                self.assertEqual(patch(self.path, installed, self.plugin, remove=True), data)
                self.assertEqual(patch(self.path, data, self.plugin, remove=True), data)

    def test_later_profile_edits_survive_uninstall(self):
        extra = b"- id: newer\n  disabled: true\n"
        for data in (None, b"[]\n", b"# example\n[]\n", b"- id: saved\n"):
            with self.subTest(data=data):
                current = patch(self.path, data, self.plugin) + extra
                restored = patch(self.path, current, self.plugin, remove=True)
                self.assertEqual(restored, (data or b"").replace(b"[]", b"") + extra)
                self.assertNotIn(b"baliza-global", restored)

    def test_unrecognized_or_conflicting_overrides_are_preserved(self):
        basic = patch(self.path, b"[]\n", self.plugin)
        for data in (b"\xff", b"invalid\0", b"unsupported: map\n", b"[{id: unknown}]",
                     b"- id: foreign\n---\n- id: another\n", b"- id: baliza-global\n",
                     basic + basic, basic + b"[]\n", basic.replace(b"enabled: true", b"enabled: false"),
                     basic.replace(b"harness.mjs", b"someone-else.mjs")):
            for remove in (False, True):
                with self.subTest(remove=remove, data=data), self.assertRaises(ValueError):
                    patch(self.path, data, self.plugin, remove=remove)
