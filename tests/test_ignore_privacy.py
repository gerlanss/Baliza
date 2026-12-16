"""Ignore rules protect source inventory in disposable projects."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json

from baliza.__main__ import main
from baliza.portable import inventory


class IgnoreInventory(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, name, value="export function example() {}\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf8")

    def names(self):
        return {name for name, _ in inventory(self.root)}

    def test_no_repository_with_private_and_nested_rules(self):
        self.put(".gitignore", "private/\n*.local.js\n")
        self.put("main.js")
        self.put("private/secret.js")
        self.put("ignore.local.js")
        self.put("nested/.gitignore", "*.js\n!allow.js\n")
        self.put("nested/allow.js")
        self.put("nested/ignore.js")
        self.assertEqual(self.names(), {"main.js", "nested/allow.js"})
        self.assertFalse((self.root / ".git").exists())

    def test_rule_changes_affect_subsequent_inventory(self):
        self.put("main.js")
        self.put("private/item.js")
        self.assertIn("private/item.js", self.names())
        self.put(".gitignore", "private/\n")
        self.assertEqual(self.names(), {"main.js"})
        self.put(".gitignore", "")
        self.assertIn("private/item.js", self.names())

    def test_paths_with_spaces_and_unicode(self):
        self.put(".gitignore", "dados privados/\n")
        self.put("dados privados/operação.js")
        self.put("área pública/código.js")
        self.assertEqual(self.names(), {"área pública/código.js"})

    def test_ignored_tracked_file_is_not_read(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.put("private/item.js")
        subprocess.run(["git", "-C", str(self.root), "add", "private/item.js"], check=True)
        self.put(".gitignore", "private/\n")
        self.put("main.js")
        self.assertEqual(self.names(), {"main.js"})

    def test_git_unavailable_with_rules_fails_closed(self):
        self.put(".gitignore", "private/\n")
        self.put("private/item.js")
        with patch("baliza.ignore.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "Git exclusion rules"):
                self.names()

    def test_new_ignore_rule_invalidates_unapplied_plan(self):
        self.put("main.js")
        self.put("private/item.js")
        def cli(*args):
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--root", str(self.root), *args])
            return code, json.loads((out if code == 0 else err).getvalue())
        self.assertEqual(cli("preference", "--answer", "Sim")[0], 0)
        code, plan = cli("integrate", "--auto")
        self.assertEqual(code, 0)
        self.put(".gitignore", "private/\n")
        code, result = cli(*plan["next"])
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "stale_plan")
        self.assertFalse((self.root / "docs/BALIZA.md").exists())


if __name__ == "__main__":
    unittest.main()
