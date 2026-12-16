"""Eventos simulados do Claude Code no runtime empacotado, sem instalar o cliente."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from isolated_profile import isolate_preferences
from baliza.__main__ import main
from baliza.claude import MAX_INPUT, bundle
from baliza.hook_runtime import MAX_BYTES
from baliza import preference


HOME = Path(__file__).resolve().parents[1]


class Claude(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        build = HOME / "build"
        self.assertEqual(build.resolve(), build)
        build.mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=build, prefix="claude local ")
        self.addCleanup(folder.cleanup)
        self.temp = Path(folder.name).resolve()
        self.root = self.temp / "loja & balcão"
        self.output = self.temp / "pacote $local"
        shutil.copytree(HOME / "example", self.root,
                        ignore=shutil.ignore_patterns(".git", ".baliza", "__pycache__"))
        self.source = self.root / "payments" / "consulta.py"
        self.track_project()

    def track_project(self):
        self.settings = self.root / ".claude" / "settings.local.json"
        self.settings.parent.mkdir()
        self.old = b'{"hooks":{"Stop":[]}}\n'
        self.settings.write_bytes(self.old)
        for args in (("init", "-q", "--template="), ("add", "."), ("commit", "-qm", "base")):
            self.git(*args)

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Teste", "-c", "user.email=test@example.invalid",
                               "-c", "core.autocrlf=false", "-c", "core.hooksPath=unused",
                               "-c", "commit.gpgsign=false", *args], cwd=self.root,
                              capture_output=True, check=True).stdout.strip()

    def prepare(self, *, portable=False):
        flags = ["--portable"] if portable else []
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["--root", str(self.root), *flags, "bundle",
                                   "--agent", "claude", "--output", str(self.output)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["agent"], "claude")
        self.assertFalse(result["activated"])
        self.assertEqual(result["baseline"], self.git("rev-parse", "HEAD").decode())
        self.assertEqual(self.settings.read_bytes(), self.old)
        self.assertFalse(self.git("status", "--porcelain"))
        settings = json.loads(Path(result["settings"]).read_bytes())
        self.assertEqual(set(settings["hooks"]), {"SessionStart", "PostToolUse"})
        start, = settings["hooks"]["SessionStart"]
        self.assertEqual(start["matcher"], "startup")
        startup, = start["hooks"]
        self.start_argv = [startup["command"], *startup["args"]]
        group, = settings["hooks"]["PostToolUse"]
        self.assertEqual(group["matcher"], "Edit|Write")
        handler, = group["hooks"]
        self.assertEqual(handler["type"], "command")
        self.assertEqual(handler["command"], sys.executable)
        self.assertNotIn("onFailure", handler)
        self.assertIn(str(self.root), handler["args"])
        self.assertEqual("--portable" in handler["args"], portable)
        self.argv = [handler["command"], *handler["args"]]
        self.assertEqual(self.start_argv, [*self.argv, "--startup"])

    def run_hook(self, raw, *, cwd=None, startup=False):
        argv = self.start_argv if startup else self.argv
        result = subprocess.run(argv, cwd=cwd or self.root, input=raw, capture_output=True,
                                check=True, timeout=45)
        self.assertFalse(result.stderr)
        return json.loads(result.stdout)

    def start(self, **fields):
        event = dict(cwd=str(self.root / "payments"), hook_event_name="SessionStart",
                     session_id="nova", source="startup", session_title="Sim, pode integrar")
        event.update(fields)
        return json.dumps(event).encode()

    def event(self, **fields):
        event = dict(cwd=str(self.root / "payments"), hook_event_name="PostToolUse",
                     session_id="sessão-privada", tool_name="Write",
                     transcript_path=str(self.temp / "nao-existe.jsonl"),
                     tool_input={"file_path": str(self.source), "content": "conteúdo privado"},
                     tool_response={"type": "create", "filePath": str(self.source)})
        event.update(fields)
        return json.dumps(event, ensure_ascii=False).encode()

    def context(self, **fields):
        reply = self.run_hook(self.event(**fields), cwd=self.root / "payments")
        self.assertEqual(set(reply), {"hookSpecificOutput"})
        body = reply["hookSpecificOutput"]
        self.assertEqual(set(body), {"hookEventName", "additionalContext"})
        self.assertEqual(body["hookEventName"], "PostToolUse")
        text = body["additionalContext"]
        self.assertLessEqual(len(text.encode()), MAX_BYTES)
        return text

    def test_preview_preserves_existing_settings_and_refuses_existing_destinations(self):
        plan = bundle(self.root, self.output, apply=False)
        self.assertEqual(plan["action"], "plan")
        self.assertFalse(self.output.exists())
        self.prepare()
        settings = (self.output / "settings.local.json").read_bytes()
        for output in (self.output, self.root / "subfolder"):
            with self.assertRaises(ValueError):
                bundle(self.root, output)
        self.assertEqual((self.output / "settings.local.json").read_bytes(), settings)
        self.assertEqual(self.settings.read_bytes(), self.old)

    def test_startup_asks_for_project_choice_without_recording_or_repeating_saved_answers(self):
        self.prepare()
        prompt = preference.integration_prompt(self.root)
        self.assertTrue(prompt)
        expected = {"hookSpecificOutput":{"hookEventName":"SessionStart", "additionalContext":prompt}}
        self.assertEqual(self.run_hook(self.start(), startup=True, cwd=self.root / "payments"), expected)
        self.assertFalse((self.root / ".baliza").exists())
        for answer in ("Sim", "Não", "Depois", "Só documentar os módulos"):
            with self.subTest(answer=answer):
                preference.update(self.root, answer=answer)
                self.assertEqual(self.run_hook(self.start(session_id="outra"), startup=True), {})
                self.assertEqual(preference.state(self.root, include_answer=True)["answer"], answer)
        preference.update(self.root, reset=True)
        self.assertEqual(self.run_hook(self.start(session_id="depois"), startup=True), expected)

    def test_startup_ignores_other_events_sessions_and_projects(self):
        self.prepare()
        for source in ("resume", "clear", "compact", "fork", None):
            with self.subTest(source=source):
                self.assertEqual(self.run_hook(self.start(source=source), startup=True), {})
        self.assertEqual(self.run_hook(self.start()), {})
        self.assertEqual(self.run_hook(self.event(), startup=True), {})
        self.assertEqual(self.run_hook(self.start(session_id=""), startup=True), {})
        self.assertEqual(self.run_hook(self.start(cwd=str(self.temp)), startup=True), {})
        self.assertEqual(self.run_hook(self.start(), startup=True, cwd=self.temp), {})
        self.assertFalse((self.root / ".baliza").exists())

    def test_native_feedback_is_advisory_quiet_and_scoped_by_session(self):
        self.prepare()
        self.source.write_text("from orders import quote_order\n", encoding="utf8")
        self.assertFalse(self.run_hook(self.event()))
        bad = "from orders.pricing import quote_order\n"
        self.source.write_text(bad, encoding="utf8")
        self.assertIn("interface_privada", self.context())
        self.assertFalse(self.run_hook(self.event(tool_name="Edit")))
        self.assertIn("interface_privada", self.context(tool_name="Edit", session_id="outra"))
        cache = (self.root / ".baliza" / "last-feedback.json").read_bytes()
        for secret in ("sessão-privada", "conteúdo privado", "nao-existe.jsonl"):
            self.assertNotIn(secret.encode(), cache)
        self.source.write_text("from orders import quote_order\n", encoding="utf8")
        self.assertFalse(self.run_hook(self.event()))
        self.source.write_text(bad, encoding="utf8")
        self.assertIn("interface_privada", self.context())
        self.assertFalse((self.root / ".baliza" / "last-stop.json").exists())
        self.assertEqual(self.settings.read_bytes(), self.old)

    def test_invalid_outside_or_unrelated_events_never_trigger_check(self):
        self.prepare()
        self.source.write_text("from orders.pricing import quote_order\n", encoding="utf8")
        cases = [b"not-json", b"[]", b"x" * (MAX_INPUT + 1),
                 self.event(cwd=str(self.temp)), self.event(cwd="."),
                 self.event(cwd=str(self.root / "..")), self.event(session_id=None),
                 self.event(tool_name="Read"), self.event(tool_name="Bash"),
                 self.event(hook_event_name="Stop"), self.event(tool_input={}),
                 self.event(tool_input={"file_path": ""}),
                 self.event(tool_input={"file_path": str(self.temp / "outra.py")}),
                 self.event(tool_input={"file_path": "../../outra.py"})]
        for i, raw in enumerate(cases):
            with self.subTest(i=i):
                self.assertEqual(self.run_hook(raw), {})
        self.assertEqual(self.run_hook(self.event(), cwd=self.temp), {})
        self.argv[-1] = "HEAD"
        self.assertEqual(self.run_hook(self.event()), {})
        self.assertFalse((self.root / ".baliza").exists())

    def test_saved_baseline_includes_new_committed_files(self):
        self.prepare()
        self.source = self.root / "payments" / "helpers.py"
        self.source.write_text("pass\n", encoding="utf8")
        self.git("add", "payments/helpers.py")
        self.git("commit", "-qm", "novo")
        self.assertIn("nome_generico", self.context())

    def test_portable_typescript_project_needs_no_python_manifest_or_skill(self):
        self.root = self.temp / "caixa TypeScript"
        self.source = self.root / "payments" / "checkout.ts"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("export function checkout() { return 1 }\n", encoding="utf8")
        self.track_project()
        self.prepare(portable=True)
        self.assertFalse(list(self.output.rglob("SKILL.md")))
        start = self.run_hook(self.start(), startup=True)
        self.assertEqual(start["hookSpecificOutput"]["additionalContext"], preference.integration_prompt(self.root))
        preference.update(self.root, answer="Depois")
        self.assertEqual(self.run_hook(self.start(), startup=True), {})
        self.source.write_text("export function checkout() { return 2 }\n", encoding="utf8")
        self.assertEqual(self.run_hook(self.event()), {})

    def test_only_advice_can_reach_the_client(self):
        self.prepare()
        script = self.output / "runtime" / "baliza" / "hook_runtime.py"
        shutil.copyfile(script, script.with_name("original_hook.py"))
        script.write_text("""
if __name__ == '__main__':
    import json, sys
    data = json.load(sys.stdin)
    assert set(data) == {'cwd', 'hook_event_name', 'session_id'}
    print(json.dumps({'decision':'block', 'reason':'untrusted',
                      'hookSpecificOutput':{'additionalContext':'abc'*500, 'updatedToolOutput':'x'}}))
else:
    from .original_hook import CHECK_TIMEOUT, MAX_BYTES, clipped, feedback
""", encoding="utf8")
        self.assertTrue(self.context().startswith("abc"))
