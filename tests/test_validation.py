"""Verifiable plans for local validation without executing the project."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from baliza.portable import Project
from baliza.test_gate import RUNNER
from baliza.validation import discover


NODE_CASE = 'import test from "node:test";\ntest("exemplo", () => {});\n'


class Discovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def plan(self):
        with patch("subprocess.run", side_effect=AssertionError("execução na descoberta")):
            actions = discover(Project(self.root, persist=False))
        self.assertFalse((self.root / ".baliza").exists())
        self.assertTrue(all(len(action["evidence"]) < 160 for action in actions))
        return actions

    def test_deckflow_shape_and_installed_loaders(self):
        self.put("tsconfig.json", '{"compilerOptions":{"incremental":true}}')
        self.put("package.json", '{"scripts":{"test":"evil","typecheck":"evil"}}')
        self.put("tests/payment-settlement.test.ts", NODE_CASE)
        self.assertEqual(self.plan(), [])
        self.put("node_modules/typescript/bin/tsc", "/* tsc */")
        self.put("node_modules/tsx/package.json", '{"name":"tsx"}')
        self.assertEqual([a["kind"] for a in self.plan()], ["types"])
        self.put("node_modules/tsx/dist/loader.mjs", "/* loader */")
        actions = self.plan()
        self.assertEqual([a["kind"] for a in actions], ["types", "tests"])
        self.assertEqual([a["argv"] for a in actions], [
            ["node", "node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
            ["node", "--import", "tsx", "--test", "tests/payment-settlement.test.ts"],
        ])

    def test_javascript_aliases_and_commonjs_are_sorted(self):
        self.put("tests/z.mjs", 'import { test as run } from "node:test"; run("x", () => {});')
        self.put("a.spec.cjs", 'const {it} = require("node:test"); it("ok", () => {});')
        self.put("demo.js", NODE_CASE)
        self.put("tests/empty.js", 'import test from "node:test";\n')
        self.put("tests/comments.js", "// " + NODE_CASE)
        self.put("tests/unrelated.spec.ts", NODE_CASE)
        self.assertEqual([a["argv"] for a in self.plan()],
                         [["node", "--test", "a.spec.cjs", "tests/z.mjs"]])

    def test_unittest_reads_the_validated_directory_only(self):
        self.put("qa/test_sales.py", "raise AssertionError('não importar durante a descoberta')")
        command = ["python", "-m", "unittest", "discover", "-s", "qa"]
        manifest = dict(schema=1, modules=[], test_command=command)
        self.put("architecture.json", json.dumps(manifest))
        action, = self.plan()
        self.assertIn("architecture.json", action["evidence"])
        self.assertEqual(action["argv"], [sys.executable, "-I", "-B", "-c", RUNNER, "qa"])
        manifest["test_command"] = ["python", "-c", "raise Exception()"]
        self.put("architecture.json", json.dumps(manifest))
        self.assertEqual(self.plan(), [])

    def test_unittest_without_manifest_needs_import_evidence(self):
        self.put("tests/test_order.py", '# import unittest\n"from unittest import TestCase"\n')
        self.put("src/orders.py", "import unittest")
        self.put("tests/example.py", "import unittest")
        self.assertEqual(self.plan(), [])
        self.put("tests/test_order.py", "from unittest import TestCase\n")
        action, = self.plan()
        self.assertEqual(action["argv"][-1], "tests")
        self.assertIn("test_order.py", action["evidence"])

    def test_unsupported_compiler_settings_and_unsafe_arguments(self):
        self.put("node_modules/typescript/bin/tsc", "/* tsc */")
        self.put("app.ts", "export const n = 1;")
        self.put("--watch.test.js", NODE_CASE)
        self.put("tests/ok.js", NODE_CASE)
        for text in ("{", "[]", '{"compilerOptions":{"composite":true}}',
                     '{"references":[{"path":"./other"}]}', '{"compilerOptions":{"noCheck":true}}'):
            self.put("tsconfig.json", text)
            self.assertEqual(self.plan(), [])

    def test_oversized_batch_does_not_claim_partial_test_run(self):
        for n in range(129):
            self.put(f"tests/order{n}.js", NODE_CASE)
        self.assertEqual(self.plan(), [])
