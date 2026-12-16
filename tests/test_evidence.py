"""Somente a saída da invocação local identificada pode compor um recibo."""
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
import json
import os
from pathlib import Path
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from baliza import evidence, integration, preference, validation
from baliza.__main__ import main
from baliza.hook_runtime import normalized_tests
from baliza.portable import Project


UNITTEST = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
CASE = ("import unittest\nclass Price(unittest.TestCase):\n"
        "    def test_price(self): self.assertEqual(2, 2)\n"
        "    @unittest.skip('ignorado')\n    def test_skip(self): pass\n")


class PortableEvidence(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.put("tests/test_price.py", CASE)
        self.file = self.root / evidence.EVIDENCE

    def put(self, path, data):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data.encode("utf-8"))

    def read(self):
        with patch("subprocess.run", side_effect=AssertionError("consulta executou código")):
            result = evidence.status(Project(self.root, persist=False))
        self.assertEqual(normalized_tests(result)["status"], result["status"])
        return result

    def execute(self, *args):
        with redirect_stderr(StringIO()):
            return evidence.run(self.root, list(args), quiet=True)

    def cli(self, *args, code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            actual = main(["--root", str(self.root), "--portable", *args])
        self.assertEqual(actual, code, err.getvalue())
        if code == 0:
            self.assertFalse(err.getvalue())
        return json.loads(out.getvalue()), err.getvalue()

    def test_portable_cli_reuses_only_same_approved_invocation_and_inputs(self):
        args = ("test", "--run", "--reuse", "--", *UNITTEST)
        first, _ = self.cli(*args)
        with patch("subprocess.run", side_effect=AssertionError("nova execução inesperada")):
            repeated, _ = self.cli(*args)
            checked, _ = self.cli("check", "--all", "--test-status")
        self.assertTrue(repeated["reused"])
        self.assertEqual(first["tests"], repeated["tests"])
        self.assertEqual(checked["tests"], repeated["tests"])
        changed, _ = self.cli(*args, "-v")
        self.assertFalse(changed.get("reused"))
        self.put("tests/test_price.py", CASE.replace("2, 2", "2, 3"))
        failed, detail = self.cli(*args, "-v", code=1)
        self.assertEqual(failed["tests"]["status"], "falhou")
        self.assertIn("AssertionError", detail)
        again, _ = self.cli(*args, "-v", code=1)
        self.assertFalse(again.get("reused"))

    def test_stderr_is_bounded_and_success_is_quiet(self):
        args = ("test", "--run", "--", sys.executable, "-B", "-c")
        self.cli(*args, "print('x'*4096)")
        _, err = self.cli(*args, "print('x'*4096 + ' detail'); raise SystemExit(2)", code=1)
        self.assertIn("detail", err)
        self.assertLessEqual(len(err.encode("utf-8")), 900)

    def test_unittest_real_failure_and_success_bound_to_content_and_command(self):
        self.assertEqual(self.read(), dict(status="nao_verificado", configured=False, reason="sem_comando"))
        self.assertFalse(self.file.exists())
        result = self.execute(*UNITTEST)
        proof = self.read()
        self.assertEqual(proof, result["tests"])
        self.assertEqual(proof["command_sha256"], evidence.command_sha256(UNITTEST))
        self.assertNotEqual(proof["command_sha256"], evidence.command_sha256(UNITTEST + ["-v"]))
        self.assertEqual((proof["runner"], proof["count"], proof["failed"]), ("unittest", 1, 0))
        self.assertEqual(proof["status"], "aprovado")
        self.put("tests/test_price.py", CASE.replace("2, 2", "2, 3"))
        self.assertEqual(self.read()["reason"], "resultado_desatualizado")
        self.assertFalse(self.read()["configured"])
        self.execute(*UNITTEST)
        result = self.read()
        self.assertEqual((result["status"], result["configured"], result["failed"]), ("falhou", True, 1))

    def test_arbitrary_command_and_forged_console_output_are_not_suites(self):
        self.put("pytest.log", "1 passed in 0.01s\n")
        self.put(".baliza/last-stop.json", '{"tests":{"status":"aprovado"}}')
        result = self.execute(sys.executable, "-B", "-c", "print('super-private\\n1 passed in 0.01s')", "pytest")
        self.assertEqual(result["status"], "aprovado")
        self.assertEqual(self.read()["status"], "nao_verificado")
        self.assertNotIn("super-private", self.file.read_text("utf-8"))
        self.put("pytest.py", "print('3 passed in 0.03s')")
        self.execute(sys.executable, "-B", "-m", "pytest")
        self.assertFalse(self.read()["configured"])

    def test_preserve_real_tests_after_typecheck_and_invalidate_config_change(self):
        previous = self.execute(*UNITTEST)["tests"]
        self.assertFalse(self.execute(sys.executable, "-B", "-c", "pass")["tests"]["configured"])
        self.assertEqual(previous, self.read())
        self.put("pytest.ini", "[pytest]\n")
        project = Project(self.root, persist=False)
        self.assertEqual(evidence.last_command(project)["reason"], "resultado_desatualizado")
        self.assertEqual(evidence.status(project)["reason"], "resultado_desatualizado")

    def test_long_typecheck_cannot_restore_a_previous_success(self):
        self.put("tests/test_price.py", CASE.replace("self.assertEqual(2, 2)",
                 "self.assertFalse(__import__('pathlib').Path('fail').exists())"))
        self.assertEqual(self.execute(*UNITTEST)["tests"]["status"], "aprovado")
        run = subprocess.run
        def interleave(argv, **kwargs):
            # Termina uma segunda suíte enquanto o typecheck ainda está em curso.
            if "-c" in argv:
                self.put("fail", "")
                self.assertEqual(self.execute(*UNITTEST)["tests"]["status"], "falhou")
            return run(argv, **kwargs)
        with patch("subprocess.run", side_effect=interleave):
            self.execute(sys.executable, "-B", "-c", "pass")
        self.assertEqual(self.read()["status"], "falhou")
        self.assertEqual(evidence.last_command(Project(self.root, persist=False))["status"], "aprovado")
        self.assertFalse((self.root / ".baliza/portable-command.lock").exists())

    def test_unittest_uses_its_own_stream_and_rejects_duplicate_summaries(self):
        fake = "Ran 9 tests in 0.002s\n\nOK"
        skipped = CASE.replace("    def test_price", "    @unittest.skip('')\n    def test_price")
        self.put("tests/test_price.py", f"print({fake!r})\n" + skipped)
        self.execute(*UNITTEST)
        self.assertFalse(self.read()["configured"])
        self.put("tests/test_price.py", f"import sys\nprint({fake!r}, file=sys.stderr)\n" + CASE)
        self.execute(*UNITTEST)
        self.assertFalse(self.read()["configured"])

    def test_ignored_directories_are_not_test_inputs(self):
        self.put("build/tests/test_price.py", CASE)
        for flag in ("--start-directory=build/tests", "-sbuild/tests"):
            result = self.execute(*UNITTEST[:-2], flag)
            self.assertEqual(result["exit_code"], 0)
            self.assertFalse(self.read()["configured"])
        files = {"price.py": "price = 3"}
        self.assertFalse(validation.has_inputs("pytest", ["pytest", "vendor/tests"], files))
        self.assertFalse(validation.has_inputs("pytest", ["pytest", "node_modules/tests"], files))
        self.assertTrue(validation.has_inputs("phpunit", ["php", "vendor/bin/phpunit"], {"a.php": ""}))

    @unittest.skipUnless(find_spec("pytest"), "pytest não instalado")
    def test_reuse_rechecks_pytest_selection_without_altering_parent_environment(self):
        self.put("tests/test_price.py", "def test_good(): pass\ndef test_bad(): assert False\n")
        args = [sys.executable, "-B", "-m", "baliza", "--root", str(self.root), "--portable",
                "test", "--run", "--reuse", "--", sys.executable, "-B", "-m", "pytest", "-q"]
        def selected(pattern):
            env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="-k " + pattern)
            result = subprocess.run(args, cwd=Path(__file__).resolve().parents[1],
                                    env=env, capture_output=True, timeout=30)
            return json.loads(result.stdout)
        self.assertEqual(selected("test_good")["tests"]["status"], "aprovado")
        self.assertTrue(selected("test_good")["reused"])
        result = selected("test_bad")
        self.assertFalse(result.get("reused"))
        self.assertEqual(result["tests"]["status"], "falhou")
        self.assertNotIn("test_bad", self.file.read_text("utf-8"))

    def test_empty_skipped_and_failed_discovery_do_not_approve(self):
        for code in ("", CASE.replace("    def test_price", "    @unittest.skip('')\n    def test_price")):
            self.put("tests/test_price.py", code)
            self.assertIn(self.execute(*UNITTEST)["exit_code"], (0, 5))
            self.assertEqual(self.read()["reason"], "nenhum_teste")
            self.assertFalse(self.read()["configured"])
        self.execute(*UNITTEST[:-1], "inexistente")
        self.assertFalse(self.read()["configured"])

    def test_changes_during_execution_and_incomplete_inventory(self):
        self.put("tests/test_price.py", CASE.replace("self.assertEqual(2, 2)",
                 "__import__('pathlib').Path('pytest.ini').write_text('[pytest]')"))
        self.assertEqual(self.execute(*UNITTEST)["reason"], "codigo_mudou")
        self.assertFalse(self.read()["configured"])
        self.put("bad.py", "\0")
        with self.assertRaises(ValueError):
            self.execute(*UNITTEST)

    def test_reject_corrupt_or_inconsistent_receipts_without_blocking(self):
        self.execute(*UNITTEST)
        record = json.loads(self.file.read_bytes())
        record["tests"]["suites"][0]["count"] = True
        for data in ("{", "[]", '{"tests":{"status":"aprovado"}}', json.dumps(record), " " * 8193):
            self.put(evidence.EVIDENCE, data)
            self.assertEqual(self.read(), dict(status="nao_verificado", configured=False, reason="evidencia_invalida"))

    def test_timeout_invalidates_previous_success_and_does_not_store_output(self):
        self.execute(*UNITTEST)
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(UNITTEST, 1)):
            self.assertEqual(self.execute(*UNITTEST)["reason"], "timeout")
        self.assertEqual(self.read()["reason"], "timeout")
        self.assertFalse(self.read()["configured"])

    @unittest.skipUnless(find_spec("pytest"), "pytest não instalado")
    def test_real_pytest_including_collection_only(self):
        args = (sys.executable, "-B", "-m", "pytest", "-q")
        env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="")
        run = subprocess.run
        with patch("subprocess.run", side_effect=lambda *a, **kw: run(*a, env=env, **kw)):
            self.execute(*args, "--collect-only")
            self.assertFalse(self.read()["configured"])
            self.execute(*args)
            proof = self.read()
            self.assertEqual((proof["runner"], proof["count"], proof["status"]), ("pytest", 1, "aprovado"))
            self.put("tests/test_price.py", CASE.replace("2, 2", "3, 2"))
            self.execute(*args)
            self.assertEqual(self.read()["status"], "falhou")

    @unittest.skipUnless(which("node"), "Node não instalado")
    def test_node_real_and_empty_script(self):
        command = ("node", "--test", "price.test.mjs")
        self.put("price.test.mjs", "import test from 'node:test';")
        self.assertEqual(self.execute(*command)["exit_code"], 0)
        self.assertFalse(self.read()["configured"])
        self.put("price.test.mjs", "import test from 'node:test'; test('price', () => {});")
        self.execute(*command)
        proof = self.read()
        self.assertEqual((proof["runner"], proof["count"], proof["status"]), ("node:test", 1, "aprovado"))
        self.put("price.test.mjs", "import test from 'node:test'; test('price', () => {throw Error()});")
        self.execute(*command)
        self.assertEqual(self.read()["status"], "falhou")

    def test_integrate_and_undo_do_not_leave_a_second_record(self):
        preference.update(self.root, answer="sim")
        args = ["--root", str(self.root), "integrate", "--auto", "--apply"]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(args), 0)
            self.assertIn("tests", json.loads((self.root / integration.RECEIPT).read_bytes()))
            self.assertFalse(self.file.exists())
            self.assertEqual(self.read()["status"], "aprovado")
            self.assertEqual(main([*args, "--undo"]), 0)
            self.assertEqual(self.read()["reason"], "sem_comando")


class RunnerRecognition(unittest.TestCase):
    def test_direct_commands_and_report_examples(self):
        tap = "# tests 4\n# pass 2\n# fail 1\n# cancelled 0\n# skipped 1\n# todo 0\n"
        examples = [
            ("python -B -m unittest", "unittest", "Ran 4 tests in 0.005s\n\nFAILED (failures=1, skipped=1)"),
            ("py -3 -m pytest -q", "pytest", "=== 1 failed, 2 passed, 1 skipped in 0.35s ==="),
            ("node --test", "node:test", tap),
            ("node --import tsx --test", "tsx", tap),
            ("node --test --import tsx", "tsx", tap),
            ("tsx --test", "tsx", tap),
            ("npx --no-install jest --runInBand", "jest", "Tests: 1 failed, 1 skipped, 2 passed, 4 total"),
            ("vitest run", "vitest", "  Tests  1 failed | 2 passed | 1 skipped (4)"),
            ("vendor/bin/phpunit", "phpunit", "Tests: 4, Assertions: 4, Failures: 1, Skipped: 1."),
            ("go test -v ./...", "go", "--- PASS: TestA (0.00s)\n--- FAIL: TestB (0.00s)\n--- PASS: TestC (0.00s)"),
            ("cargo test", "cargo", "test result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured;"),
            ("dotnet test", "dotnet", "Failed!  - Failed: 1, Passed: 2, Skipped: 0, Total: 3, Duration: 3 s"),
            ("./mvnw test", "maven", "[ERROR] Tests run: 4, Failures: 1, Errors: 0, Skipped: 1"),
            ("./gradlew test", "gradle", "4 tests completed, 1 failed, 1 skipped"),
        ]
        for command, name, summary in examples:
            with self.subTest(command=command):
                self.assertEqual(validation.runner(command.split()), name)
                self.assertEqual(validation.counts(name, summary), (2, 1))
                self.assertEqual(validation.counts(name, "success"), (0, 0))

    def test_shell_flags_and_similar_subcommands_are_opaque(self):
        for command in ("npm test", "echo pytest", "node fake.js --test", "node -e test --test",
                        "pytest --collect-only", "pytest --version", "cargo test --no-run",
                        "go test --list", "python demo.py -m unittest", "python -c pytest",
                        "python -m pip install pytest", "node_modules/.bin/tsc --noEmit",
                        "pytest /external/test_price.py", "pytest tests/../../other.py"):
            with self.subTest(command=command):
                self.assertIsNone(validation.runner(command.split()))
