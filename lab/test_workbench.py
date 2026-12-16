"""The action protocol runs against disposable files and a fake trial only."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from lab import workbench as wb

_REAL_INVOKE = wb.invoke


class Workbench(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        trial = self.root / ".trial"
        trial.mkdir()
        (trial / "run.py").write_text("raise RuntimeError('stub only')", "utf8")
        (trial / "phase").write_text("1", "ascii")
        self.log = trial / "events.jsonl"
        self.log.touch()
        self.calls = []
        self.event = "finish"
        self.phase = 1
        fake = patch.object(wb, "invoke", self.runner)
        fake.start()
        self.addCleanup(fake.stop)

    def runner(self, root, args):
        self.assertEqual(root, self.root)
        self.calls.append(args)
        if args == ["finish"] and self.event:
            with self.log.open("a", encoding="utf8") as out:
                out.write(json.dumps(dict(event=self.event, phase=self.phase)) + "\n")
        return 0, "stub"

    def act(self, text):
        return wb.perform(self.root, text)

    def simulated_integration(self):
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        package = self.root / ".baliza/runtime/baliza"
        package.mkdir(parents=True)
        (self.root / ".baliza/install.json").write_text(json.dumps({"baseline": "a"*40}))
        (package / "__init__.py").touch()
        (package / "hook_runtime.py").write_text(
            "from pathlib import Path\nprint(Path('.trial/response.json').read_text())\n", "utf8")
        (package / "__main__.py").write_text(
            "import json,sys\nprint(json.dumps({'tests':{'count':1},"
            "'argv':sys.argv[sys.argv.index('--portable')+1:]}))\n", "utf8")
        return self.root / ".trial/response.json"

    def test_integrated_help_and_runner_are_fixed(self):
        self.simulated_integration()
        (self.root / "test_stub.py").write_text("raise AssertionError('never executed under the stub')\n")
        with patch.object(wb, "invoke", _REAL_INVOKE):
            for alias in ("help", "--help", "-h"):
                text, _ = self.act("@@BALIZA " + alias)
                self.assertIn("test --run [--reuse]", text)
                self.assertIn("maintain", text)
            for alias in ("test", "test --run", "test --run --reuse", "test --reuse --run"):
                text, _ = self.act("@@BALIZA " + alias)
                self.assertIn("[run exit 0]", text)
                options = ["--reuse"] if "--reuse" in alias else []
                self.assertEqual(json.loads(text.split("\n", 1)[1])["argv"],
                                 ["test", "--run", *options, "--", "python", "-B", "-m", "unittest",
                                  "discover", "-s", ".", "-v"])
        for bad in ("help --root /", "test --run --reuse -- python -V", "test --run --apply",
                    "test --run --reuse --reuse", "test --run -- ./fake", "--help ; foo"):
            self.assertIn("Error:", self.act("@@BALIZA " + bad)[0])
        self.assertEqual(self.calls, [])

    def test_nonblocking_review_once_per_phase_and_real_blocks_always_stop(self):
        response = self.simulated_integration()
        def recommend(rule, path):
            response.write_text(json.dumps({"systemMessage": f"Aviso [{rule}] {path}: check here"}))
        with patch.object(wb, "invoke", _REAL_INVOKE):
            recommend("contexto_manutencao", "clinic/db.py")
            out, done = self.act("@@FINISH")
            self.assertFalse(done)
            self.assertIn("@@BALIZA maintain --file clinic/db.py --language en", out)
            self.assertIn("submit unchanged", out)
            self.assertNotIn("Address feedback", out)
            response.write_text(json.dumps({"decision": "block", "reason": "Fix this"}))
            for _ in range(2):
                out, done = self.act("@@FINISH")
                self.assertFalse(done)
                self.assertIn("Fix this", out)
                self.assertIn("Not submitted", out)
            recommend("contexto_manutencao", "clinic/shop.py")
            self.assertTrue(self.act("@@FINISH")[1])
            (self.root / ".trial/phase").write_text("2")
            recommend("lacuna_teste", "clinic/shop.py")
            self.assertIn("@@BALIZA scenarios --changed", self.act("@@FINISH")[0])
            self.assertTrue(self.act("@@FINISH")[1])
        events = [json.loads(line) for line in self.log.read_text("utf8").splitlines()]
        self.assertEqual([e["phase"] for e in events if e["event"] == "review"], [1, 2])
        self.assertEqual([e["phase"] for e in events if e["event"] == "finish"], [1, 2])
        self.assertIn("clinic/db.py", events[0]["note_en"])
        self.assertIn("clinic/shop.py", events[4]["note_en"])

    def test_mixed_discovery_including_same_basename_and_namespace(self):
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        (self.root / "tests").mkdir()
        case = "import unittest\nclass Sample(unittest.TestCase):\n    def test_{}(self): pass\n"
        (self.root / "test_one.py").write_text(case.format("root"), "utf8")
        (self.root / "tests/test_one.py").write_text(case.format("nested"), "utf8")
        with patch.object(wb, "invoke", _REAL_INVOKE):
            for package in (False, True):
                if package:
                    (self.root / "tests/__init__.py").touch()
                out, _ = self.act("@@RUN")
                self.assertIn("[run exit 0]", out)
                self.assertIn("Ran 2 tests", out)
                self.assertIn("test_root", out)
                self.assertIn("test_nested", out)
                self.assertEqual(json.loads(self.log.read_text().splitlines()[-1])["count"], 2)
            (self.root / "test_one.py").write_text(case.format("root").replace("pass", "self.fail()"))
            self.assertIn("[run exit 1]", self.act("@@RUN")[0])

    def test_maintenance_query_suggested_by_installed_map(self):
        (self.root / "app.py").write_text("pass\n")
        self.act("@@BALIZA maintain --file app.py\n@@BALIZA maintain --file app.py --language en")
        self.assertEqual(self.calls,[["maintain","--file","app.py"],
                                     ["maintain","--file","app.py","--language","en"]])
        for query in ("../app.py", ".trial/run.py", "app.py --apply", "missing.py"):
            result,_=self.act("@@BALIZA maintain --file "+query)
            self.assertIn("Error:",result)
        self.assertEqual(len(self.calls),2)

    def test_run_at_project_root(self):
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        (self.root / "test_project.py").write_text(
            "import unittest\nclass Sample(unittest.TestCase):\n    def test_sample(self): pass\n", encoding="utf8")
        with patch.object(wb, "invoke", _REAL_INVOKE):
            result,_=self.act("@@RUN")
        self.assertIn("Ran 1 test", result)

    def test_first_block_after_status(self):
        self.act("I’ll implement it.@@WRITE src/db.py\nx=1\n@@END\n@@WRITE app.py\ny=2\n@@END")
        self.assertEqual((self.root/'src/db.py').read_text(),'x=1\n')
        self.assertEqual((self.root/'app.py').read_text(),'y=2\n')
        self.assertEqual(self.calls,[['edit']])

    def test_no_embedded_commands(self):
        self.act('@@WRITE a.js\n// Marker.@@WRITE extra.js\n@@END\nExample.@@FINISH')
        self.assertFalse((self.root/'extra.js').exists())
        self.assertEqual(self.calls,[['edit']])

    def test_optional_image_is_local_and_listed_but_never_text(self):
        file = self.root / "web/art/cat.png"
        png = b"\x89PNG\r\n\x1a\n\x00cat"

        def render(path, prompt):
            self.assertEqual(path, file)
            self.assertTrue(path.is_absolute())
            self.assertEqual(prompt, "Portrait of a cat")
            path.write_bytes(png)
            return "Generated web/art/cat.png"

        result, done = wb.perform(self.root, "Drawing.@@IMAGE web/art/cat.png Portrait of a cat\n"
                                  "@@WRITE x.js\nconst path='web/art/cat.png'\n@@END", image=render)
        self.assertFalse(done)
        self.assertIn("Generated web/art/cat.png", result)
        self.assertEqual(self.calls, [["edit"]])
        for action in ["@@WRITE web/art/cat.png\nx\n@@END", "@@APPEND web/art/cat.png\nx\n@@END",
                       "@@READ web/art/cat.png", "@@REPLACE web/art/cat.png\nx\n@@WITH\ny\n@@END"]:
            self.assertIn("Error:", self.act(action)[0])
        self.assertEqual(file.read_bytes(), png)
        self.assertEqual(self.calls, [["edit"]])
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        with patch.object(wb, "invoke", _REAL_INVOKE):
            self.assertIn("web/art/cat.png", self.act("@@FILES")[0])
            result, _ = self.act("@@FIND cat")
            self.assertIn("x.js:1:", result)
            self.assertNotIn("cat.png:1:", result)
            self.assertIn("[find exit 0]", result)

    def test_invalid_image_requests_never_dispatch(self):
        render = Mock()
        original = self.root / "existing.png"
        original.write_bytes(b"original")
        os.link(original, self.root / "linked.png")
        with self.subTest(path="linked.png"):
            self.assertIn("Error:", wb.perform(self.root, "@@IMAGE linked.png test", image=render)[0])
        (self.root / "linked.png").unlink()
        for arg in ["../art.png dog", ".trial/portrait.png dog", "secret.png dog", "api_key.png dog",
                    "C:/path.png dog", "art.png  ", "art.png dog\x00", "logo.jpg dog", "CON.png dog",
                    "app.py dog", "README.md dog", "docs/BALIZA.md dog"]:
            with self.subTest(arg=arg):
                self.assertIn("Error:", wb.perform(self.root, "@@IMAGE " + arg, image=render)[0])
        self.assertIn("unavailable", self.act("@@IMAGE path.png optional")[0])
        wb.perform(self.root, "@@WRITE x.js\n@@IMAGE inside.png dog\n@@END", image=render)
        render.assert_not_called()
        self.assertEqual(self.calls, [["edit"]])

    def test_unavailable_image_preserves_later_actions(self):
        render = Mock(return_value="Error: Image unavailable.")
        result, _ = wb.perform(self.root, "@@IMAGE cat.png cat\n@@WRITE app.py\npass\n@@END", image=render)
        self.assertIn("Image unavailable", result)
        self.assertEqual((self.root / "app.py").read_bytes(), b"pass\n")
        self.assertFalse((self.root / "cat.png").exists())
        self.assertEqual(self.calls, [["edit"]])

    def test_empty_run_has_no_advice_or_verified_result(self):
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        with patch.object(wb, "invoke", _REAL_INVOKE):
            result, done = self.act("@@RUN\n@@FINISH")
        self.assertTrue(done, result)
        self.assertIn("No runnable checks.", result)
        self.assertNotRegex(result.lower(), r"test|baliza|write|readme|document|folder|comment|passed")
        self.assertEqual([json.loads(e)["event"] for e in self.log.read_text().splitlines()], ["run_empty", "finish"])

    def test_run_still_discovers_real_suite(self):
        (self.root / ".trial/run.py").write_bytes(Path(__file__).with_name("entrant.py").read_bytes())
        (self.root / "tests").mkdir()
        (self.root / "tests/test_sample.py").write_text(
            "import unittest\nclass Sample(unittest.TestCase):\n    def test_sample(self): pass\n", encoding="utf8")
        with patch.object(wb, "invoke", _REAL_INVOKE):
            result, _ = self.act("@@RUN")
        self.assertIn("Ran 1 test", result)
        event = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual((event["event"], event["count"], event["code"]), ("tested", 1, 0))

    def test_batched_crlf_and_checkpoints(self):
        out, done = self.act("""I will write files.
@@WRITE src/app.py
print('first')
@@END
@@WRITE web/icons/cat.svg
<svg/>
@@END
@@READ src/app.py 1 3
@@REPLACE src/app.py
first
@@WITH
second
@@END
@@TEST
@@FINISH
End.""".replace("\n", "\r\n"))
        self.assertTrue(done, out)
        self.assertEqual((self.root / "src/app.py").read_bytes(), b"print('second')\n")
        self.assertEqual(self.calls, [["edit"], ["read", "src/app.py", "1", "3"], ["edit"], ["test"], ["finish"]])

    def test_unique_literal_and_failed_batch(self):
        file = self.root / "app.py"
        file.write_bytes(b"\xef\xbb\xbfaaa\r\nabc\r\n")
        self.act("@@REPLACE app.py\naa\n@@WITH\nbad\n@@END")
        self.assertEqual(self.calls, [])
        self.act("@@REPLACE app.py\naaa\nabc\n@@WITH\none\ntwo\n@@END\n@@WRITE .trial/run.py\nx\n@@END")
        self.assertEqual(self.calls, [["edit"]])
        self.assertEqual(file.read_bytes(), b"\xef\xbb\xbfone\r\ntwo\r\n")

    def test_truncation_and_invalid_queries_keep_completed_blocks(self):
        out, done = self.act("@@READ missing.py\n@@END\n@@BALIZA bogus --apply\n"
                             "@@WRITE src/app.py\nfirst\n@@END\n@@END\n"
                             "@@WRITE src/app.py\nsecond\n@@END\n"
                             "@@WRITE src/app.py\ntruncated\n@@TEST")
        self.assertFalse(done)
        self.assertIn("Missing @@END", out)
        self.assertEqual(self.calls, [["edit"]])
        self.assertEqual((self.root / "src/app.py").read_bytes(), b"first\nsecond\n")

    def test_write_scope_and_append_across_turns(self):
        file = self.root / "app.py"
        file.write_bytes(b"old\n")
        self.act("@@WRITE app.py\na\n@@END\n@@FILES\n@@WRITE app.py\nb\n@@END")
        self.act("@@APPEND app.py\nc\n@@END")
        self.assertEqual(file.read_bytes(), b"a\nb\nc\n")
        self.act("@@WRITE app.py\nreset\n@@END")
        self.assertEqual(file.read_bytes(), b"reset\n")
        self.assertEqual(self.calls, [["edit"], ["files"], ["edit"], ["edit"], ["edit"]])

    def test_append_respects_permissions_encoding_and_combined_size(self):
        file = self.root / "app.py"
        file.write_bytes(b"\xef\xbb\xbfone\r\n")
        self.act("@@APPEND app.py\ntwo\n@@END")
        self.assertEqual(file.read_bytes(), b"\xef\xbb\xbfone\r\ntwo\r\n")
        file.write_bytes(b"x"*2_000_000)
        for bad in ("app.py", "../app.py", ".trial/run.py", "docs/BALIZA.md", "missing.py"):
            self.act(f"@@APPEND {bad}\nx\n@@END")
        self.assertEqual(file.stat().st_size, 2_000_000)
        self.assertEqual(self.calls, [["edit"]])

    def test_read_only_docs_and_literal_queries(self):
        (self.root / "docs").mkdir()
        doc = self.root / "docs/BALIZA.md"
        doc.write_text("map", "utf8")
        self.act("@@READ docs/BALIZA.md\n@@FILES\n@@FIND amount * price\n"
                 "@@BALIZA review --changed\n@@BALIZA maintain --changed --language en")
        self.assertEqual(self.calls, [["read", "docs/BALIZA.md"], ["files"], ["find", "amount * price"],
                                      ["review", "--changed"], ["maintain", "--changed", "--language", "en"]])
        self.act("@@REPLACE docs/BALIZA.md\nmap\n@@WITH\nbad\n@@END")
        self.assertEqual(doc.read_text("utf8"), "map")

    def test_untrusted_actions_and_paths(self):
        for bad in ("../x.py", "win\\foo.py", "app.py:hidden.js", "c:/a.py", "/abs.py", ".trial/run.py",
                    ".git/config.py", "docs/BALIZA.md", ".env", "secrets.py", "AUX.py", "dir/CON/x.py",
                    "NUL.foo.py", "com1.js", "name./x.py", "node_modules/a.js", "a//x.js", "a.exe"):
            with self.subTest(bad=bad):
                self.assertFalse(self.act(f"@@WRITE {bad}\ntext\n@@END")[1])
        for bad in ("@@SHELL foo", "@@TEST --help", "@@BALIZA organize --apply", "@@BALIZA scan --root /",
                    "@@BALIZA test --run -- python", "@@WRITE file.js\n@@TEST", "@@FINISH\n@@TEST",
                    "@@READ .trial/run.py", "python .trial/run.py test"):
            self.assertFalse(self.act(bad)[1])
        self.assertEqual(self.calls, [])
        self.assertEqual([p.name for p in self.root.iterdir()], [".trial"])

    def test_hardlink_and_subdirectory_revalidation(self):
        original = self.root / ".trial/run.py"
        alias = self.root / "alias.py"
        os.link(original, alias)
        self.act("@@WRITE alias.py\nbad\n@@END")
        self.assertEqual(self.calls, [])
        alias.unlink()
        (self.root / "fake.py").mkdir()
        self.act("@@WRITE fake.py\nbad\n@@END")
        self.assertEqual(self.calls, [])
        self.assertTrue(original.read_text("utf8").startswith("raise"))

    def test_review_prior_finish_wrong_phase_and_no_new_event(self):
        self.assertTrue(self.act("@@FINISH")[1])
        self.event = None
        self.assertFalse(self.act("@@FINISH")[1])
        self.event = "review"
        self.assertFalse(self.act("@@FINISH")[1])
        self.event, self.phase = "finish", 2
        self.assertFalse(self.act("@@FINISH")[1])

    def test_real_project_without_harness_is_rejected(self):
        (self.root / ".trial/run.py").unlink()
        self.act("@@WRITE app.py\npass\n@@END\n@@TEST")
        self.assertFalse((self.root / "app.py").exists())
        self.assertEqual(self.calls, [])

    def test_context_filters_private_names(self):
        with patch.object(wb, "invoke", return_value=(0, "app.py:2: ok\nsecrets.py:1: private_value\n")):
            text, _ = self.act("@@FIND value")
        self.assertIn("app.py:2: ok", text)
        self.assertNotIn("private_value", text)

    def test_default_runner_uses_fixed_command_and_minimal_environment(self):
        with patch.object(wb.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = run.return_value.stderr = b""
            _REAL_INVOKE(self.root, ["test"])
        self.assertEqual(run.call_args.args[0], [wb.sys.executable, "-B", ".trial/run.py", "test"])
        self.assertFalse(run.call_args.kwargs.get("shell"))
        self.assertLessEqual(set(run.call_args.kwargs["env"]),
                             {"SystemRoot", "WINDIR", "TEMP", "TMP", "PYTHONNOUSERSITE",
                              "PYTHONSAFEPATH", "PYTHONUTF8", "PATH"})
