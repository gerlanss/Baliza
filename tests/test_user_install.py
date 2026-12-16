"""Exercise the user CLI with private files and an in-memory Windows PATH."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from baliza import user_install, user_path


BUILD = Path(__file__).resolve().parents[1] / "build"
ORIGINAL = (r'%TOOL_HOME%\bin;"C:\Other Tools";;D:\apps;', 2)


class MemoryPath:
    def __init__(self, value=ORIGINAL):
        self.value = value
        self.writes = []

    def read(self):
        return self.value

    def replace(self, before, after):
        if self.value != before:
            raise ValueError("Stale registry state")
        self.writes.append((before, after))
        self.value = after


class UserInstallTests(unittest.TestCase):
    def setUp(self):
        BUILD.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(prefix="baliza user ", dir=BUILD)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "Programs" / "Baliza"
        self.bin = self.home / "bin"
        self.launcher = self.bin / "baliza.cmd"
        self.registry = MemoryPath()
        self.enterContext(patch("shutil.which", return_value=None))
        self.enterContext(patch.object(user_path, "announce", return_value=True))

    def manage(self, command, apply=False):
        return user_install.manage(command, apply, self.home, self.registry)

    @unittest.skipUnless(os.name == "nt", "uses the Windows command interpreter")
    def test_path_dispatch_preserves_cwd_isolation_and_exit_codes(self):
        self.manage("install", True)
        project = self.home.parent / "Projeto & teste á"
        project.mkdir()
        # Keep this synthetic checkout independent from the parent repository's
        # build/ ignore rule, even though the fixture itself lives under build/.
        subprocess.run(["git", "-C", str(project), "init", "-q", "--template="], check=True)
        (project / "baliza.py").write_text('raise SystemExit("shadow")', encoding="utf8")
        env = {**os.environ, "PATH": str(self.bin) + ";" + os.environ["PATH"], "PYTHONPATH": str(project)}
        def run(args, status):
            result = subprocess.run(f'"{os.environ["COMSPEC"]}" /d /c baliza {args}',
                                    cwd=project, env=env, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, status, result.stderr)
            return result.stdout
        self.assertIn(b"baliza ", run("--version", 0))
        self.assertFalse(json.loads(run("doctor", 1))["installed"])
        run("invalid-command", 2)
        self.assertEqual(json.loads(run(f'--root "{project}" scan --json', 0))["files"], 1)

    def test_unowned_install_directory_is_preserved(self):
        self.home.mkdir(parents=True)
        foreign = self.home / "other.txt"
        foreign.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            self.manage("install", True)
        self.assertEqual(foreign.read_bytes(), b"keep")
        self.assertFalse(self.registry.writes)

    @unittest.skipUnless(os.name == "nt", "uses the Windows command interpreter")
    def test_installed_cli_builds_both_demos_and_rejects_incomplete_checkout(self):
        self.manage("install", True)
        temp = str(self.home.parent)
        env = {**os.environ, "TEMP":temp, "TMP":temp, "TMPDIR":temp}
        for agent in ("opencode", "harness"):
            with self.subTest(agent=agent):
                info = json.loads(subprocess.check_output(
                    [str(self.launcher),"demo","--agent",agent], cwd=temp, env=env, timeout=30))
                checkout = Path(info["directory"])
                self.assertTrue(checkout.resolve().is_relative_to(self.home.parent.resolve()))
                self.assertFalse((checkout/".codex").exists())
                self.assertFalse(info["activated"])
                self.assertEqual(json.loads((Path(info["bundle"])/"project.json").read_bytes())["root"],
                                 str(checkout))
                self.assertTrue(Path(info["config"]).is_file())
                cmd = [info["launcher"], "--check"]
                subprocess.run(cmd, cwd=temp, env=env, capture_output=True, check=True, timeout=10)
                (checkout/"payments/checkout.py").unlink()
                result = subprocess.run(cmd, cwd=temp, env=env, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 1)
                self.assertIn(b"checkout.py", result.stdout)

    def test_upgrade_adds_search_adapter_without_changing_path(self):
        old = {path: data for path, data in user_install.payload().items()
               if "/native/" not in path and not path.endswith("/search-loop.mjs")}
        with patch.object(user_install, "payload", return_value=old), patch.object(user_install, "__version__", "1.0.6"):
            self.manage("install", True)
        path = self.registry.read()
        module = self.home / "app/baliza/resources/search-loop.mjs"
        self.assertFalse(module.exists())
        self.assertEqual(self.manage("install", True)["action"], "updated")
        self.assertTrue(module.is_file())
        self.assertTrue((self.home / "app/baliza/native/search-loop.mjs").is_file())
        self.assertEqual(self.registry.read(), path)
        self.assertEqual(len(self.registry.writes), 1)
        self.assertTrue(self.manage("doctor")["ok"])

    def test_plan_install_repeat_and_removal_preview(self):
        self.assertEqual(self.manage("install")["action"], "plan")
        self.assertFalse(self.home.exists())
        self.assertFalse(self.registry.writes)
        self.assertEqual(self.manage("install", True)["action"], "installed")
        self.assertTrue(self.launcher.is_file())
        self.assertEqual(self.registry.read(), (ORIGINAL[0] + ";" + str(self.bin), 2))
        report = self.manage("doctor")
        self.assertTrue(report["installed"])
        self.assertTrue(report["in_user_path"])
        self.assertFalse(report["changed_files"])
        self.assertEqual(self.manage("install", True)["action"], "unchanged")
        self.assertEqual(self.manage("uninstall")["action"], "plan-uninstall")
        self.assertTrue(self.launcher.exists())
        self.assertEqual(len(self.registry.writes), 1)

    def test_uninstall_preserves_later_entries_and_type(self):
        self.manage("install", True)
        unrelated = self.bin / "user-created.txt"
        unrelated.write_bytes(b"Keep me")
        before = r"C:\first;"
        after = r";C:\last"
        self.registry.value = (before + self.registry.read()[0] + after, 1)
        self.assertEqual(self.manage("uninstall", True)["action"], "removed")
        self.assertEqual(self.registry.read(), (before + ORIGINAL[0] + after, 1))
        self.assertFalse(self.launcher.exists())
        self.assertEqual(unrelated.read_bytes(), b"Keep me")

    def test_existing_command_from_another_install_blocks_writes(self):
        elsewhere = self.home.parent / "other" / "baliza.cmd"
        elsewhere.parent.mkdir(parents=True)
        elsewhere.write_bytes(b"another launcher")
        with patch("shutil.which", return_value=str(elsewhere)):
            with self.assertRaises(ValueError):
                self.manage("install", True)
        self.assertEqual(elsewhere.read_bytes(), b"another launcher")
        self.assertFalse(self.home.exists())
        self.assertFalse(self.registry.writes)

    def test_install_repairs_missing_path_without_duplicate(self):
        self.manage("install", True)
        self.registry.value = ORIGINAL
        report = self.manage("doctor")
        self.assertTrue(report["installed"])
        self.assertFalse(report["in_user_path"])
        self.assertFalse(report["ok"])
        self.assertEqual(self.manage("install", True)["action"], "updated")
        self.assertEqual(self.registry.read(), (ORIGINAL[0] + ";" + str(self.bin), 2))
        self.assertTrue(self.manage("doctor")["ok"])
        self.manage("uninstall", True)
        self.assertFalse(self.manage("doctor")["installed"])

    def test_uninstall_keeps_existing_path_even_when_spelled_differently(self):
        for spelling in (str(self.bin), '"' + str(self.bin).upper() + '\\' + '"'):
            with self.subTest(spelling=spelling):
                original = (spelling + r";C:\other", 1)
                self.registry = MemoryPath(original)
                self.manage("install", True)
                self.assertTrue(self.manage("doctor")["in_user_path"])
                self.manage("uninstall", True)
                self.assertEqual(self.registry.read(), original)
                self.assertFalse(self.registry.writes)

    def test_missing_and_empty_path_round_trip_separately(self):
        for original in (None, ("", 1)):
            with self.subTest(original=original):
                self.registry = MemoryPath(original)
                self.manage("install", True)
                self.assertEqual(self.registry.read(), (str(self.bin), 1 if original else 2))
                self.manage("uninstall", True)
                self.assertEqual(self.registry.read(), original)

    def test_manual_launcher_edit_is_diagnosed_and_preserved(self):
        self.manage("install", True)
        original = self.registry.read()
        self.launcher.write_bytes(b"manual edit")
        self.assertTrue(self.manage("doctor")["changed_files"])
        for command in ("install", "uninstall"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                self.manage(command, True)
            self.assertEqual(self.launcher.read_bytes(), b"manual edit")
            self.assertEqual(self.registry.read(), original)

    def test_registry_failure_leaves_no_installed_files(self):
        with patch.object(self.registry, "replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.manage("install", True)
        self.assertFalse([p for p in self.home.rglob("*") if p.is_file()])
        self.assertEqual(self.registry.read(), ORIGINAL)
        self.assertEqual(self.manage("install", True)["action"], "installed")

    def test_registry_failure_during_removal_keeps_working_install(self):
        self.manage("install", True)
        before = self.registry.read()
        with patch.object(self.registry, "replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.manage("uninstall", True)
        self.assertEqual(self.registry.read(), before)
        report = self.manage("doctor")
        self.assertTrue(report["installed"])
        self.assertFalse(report["changed_files"])

    def test_path_limit_fails_before_writing_any_file(self):
        self.registry = MemoryPath(("x" * 32766, 2))
        with self.assertRaises(ValueError):
            self.manage("install", True)
        self.assertFalse(self.registry.writes)
        self.assertFalse(self.launcher.exists())
