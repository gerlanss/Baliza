"""Local preference, free-text response, and consent before integration."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from isolated_profile import isolate_preferences

from baliza import preference
from baliza.__main__ import main
from baliza.onboarding import respond
from baliza.integration import MAP, RECEIPT
from baliza.project_map import generate


PREFERENCE = ".baliza/preferences/integracao.txt"
SOURCE = b"def total(x):\n    return x + 2\n"


class Preference(unittest.TestCase):
    def test_english_choices_preserve_conditional_consent(self):
        for answer, expected in (("Yes", "yes"), ("Yes, please", "yes"), ("No", "no"),
                                 ("No, thanks", "no"), ("Not now", "later"),
                                 ("Yes, but only the map", "custom")):
            with self.subTest(answer=answer):
                self.assertEqual(preference._classify(answer), expected)

    def test_clear_natural_choices_and_conditions(self):
        for answer, expected in (("claro que sim", "yes"), ("sim, pode fazer isso", "yes"),
                                 ("Yes, go ahead", "yes"), ("sí, intégralo", "yes"),
                                 ("não quero usar Baliza", "no"), ("sem Baliza", "no"),
                                 ("sim, mas somente o mapa", "custom"),
                                 ("yes, but not now", "custom"), ("si", "custom"),
                                 ("sí, pero sin editar archivos", "custom")):
            with self.subTest(answer=answer):
                self.assertEqual(preference._classify(answer), expected)
        self.assertEqual(preference.documentation_language("claro que sim"), "pt")
        self.assertEqual(preference.documentation_language("sí, intégralo"), "en")

    def test_unrecognized_natural_reply_never_grants_consent_automatically(self):
        before = self.files()
        for answer in ("Claro, manda bala por favor", "No, no quiero usarlo",
                       "sim, mas somente o mapa", "sí, pero sin editar archivos"):
            with self.subTest(answer=answer):
                advice = respond(self.root, answer)
                self.assertIn("No choice recorded", advice)
                self.assertIn("unambiguous", advice)
                self.assertEqual(preference.state(self.root)["status"], "ask")
                self.assertEqual(self.files(), before)
                self.assertFalse((self.root/".baliza").exists())

    def test_spanish_approval_uses_english_map_fallback(self):
        advice = respond(self.root, "sí")
        self.assertIn("Integration completed", advice)
        self.assertEqual(preference.state(self.root)["status"], "yes")
        self.assertIn("# Project map", (self.root/MAP).read_text(encoding="utf8"))

    def setUp(self):
        isolate_preferences(self)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.project("loja")
        self.answer = self.root/PREFERENCE

    def project(self, name):
        root = self.home/name
        root.mkdir()
        (root/"price.py").write_bytes(SOURCE)
        return root

    def cli(self, *args, root=None, fails=False):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = main(["--root", str(root or self.root), *args])
        response = out.getvalue() or err.getvalue()
        self.assertIn(code, (1, 2) if fails else (0,), response)
        return json.loads(response)

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_unanswered_returns_question_instead_of_executable_plan(self):
        with patch("builtins.input", side_effect=AssertionError("terminal interativo")):
            first = self.cli("preference")
            self.assertEqual(first["status"], "ask")
            self.assertTrue(first["allow_free_text"])
            self.assertIn("?", first["question"])
            self.assertTrue(first["options"])
            plan = self.cli("integrate", "--auto")
            self.assertEqual(plan["status"], "ask")
            self.assertNotIn("next", plan)
            self.cli("integrate", "--auto", "--apply", fails=True)
        self.assertFalse((self.root/".baliza").exists())
        self.assertEqual(self.files(), {"price.py": SOURCE})

    def test_negative_and_deferred_answers_prevent_writes_and_verification(self):
        before = self.files()
        with patch("subprocess.run", side_effect=AssertionError("execução indevida")):
            for text, expected in [("Não", "no"), ("nao", "no"), ("Depois", "later"),
                                   ("Não, obrigado!", "no"), ("Não, não quero integrar", "no"),
                                   ("sem Baliza", "no"), ("Depois, obrigada.", "later")]:
                with self.subTest(answer=text):
                    self.cli("preference", "--answer", text)
                    self.assertEqual(self.cli("preference")["status"], expected)
                    self.assertEqual(self.files(), before)
                    self.assertFalse((self.root/".baliza").exists())
                    original = self.files()
                    self.cli("integrar", "--auto", "--apply", fails=True)
                    self.cli("integrate", "--annotate", "price.py", "--apply", "--verify",
                             sys.executable, "-c", "pass", fails=True)
                    self.assertEqual(original, self.files())

    def test_plugin_refusal_only_records_the_choice_without_scanning_or_advice(self):
        for answer in ("Não", "Depois"):
            with self.subTest(answer=answer):
                root = self.home/answer
                root.mkdir()
                with patch("os.scandir", side_effect=AssertionError("listagem após recusa")):
                    self.assertEqual(respond(root, answer), "")
                    self.assertEqual(respond(root, "Sim"), "")
                self.assertEqual(list(root.iterdir()), [])
                choice = self.cli("preference", root=root)
                self.assertEqual(choice["answer"], answer)
                self.assertFalse(Path(choice["file"]).is_relative_to(root))
                self.assertEqual(preference.integration_prompt(root), "")

    def test_refusal_is_scoped_to_the_exact_root_and_reset_reopens_only_that_root(self):
        sibling = self.home/"other"/self.root.name
        sibling.mkdir(parents=True)
        first = self.cli("preference", "--answer", "Não", "--apply")
        self.assertEqual(first["status"], "no")
        self.assertEqual(self.cli("preference", root=sibling)["status"], "ask")
        self.assertEqual(self.cli("preference", root=self.root/".")["status"], "no")
        self.cli("preference","--answer","Depois",root=sibling)
        self.assertEqual(self.cli("preference","--reset")["status"], "ask")
        self.assertFalse(Path(first["file"]).exists())
        self.assertEqual(self.cli("preference", root=sibling)["status"], "later")
        self.assertFalse((self.root/".baliza").exists())
        self.assertFalse(list(sibling.iterdir()))

    def test_profile_never_authorizes_integration_or_leaves_a_stale_refusal(self):
        denied = self.cli("preference", "--answer", "Não")
        path = Path(denied["file"])
        self.assertTrue(path.is_file())
        self.assertNotIn(self.root.name, path.name)
        path.write_bytes(b"sim\n")
        self.cli("integrate", "--auto", "--apply", fails=True)
        self.assertFalse((self.root/".baliza").exists())
        path.write_bytes(b"no\n")
        self.assertEqual(self.cli("preference","--answer","Sim")["status"],"yes")
        self.assertFalse(path.exists())
        self.assertEqual(self.answer.read_bytes(), b"Sim\n")

    def test_profile_unavailable_never_falls_back_to_project(self):
        isolate_preferences(self, self.root)
        self.cli("preference", "--answer", "Não", "--apply", fails=True)
        self.assertEqual(list(self.root.iterdir()), [self.root/"price.py"])

    def test_competing_first_answers_do_not_create_a_local_acceptance(self):
        path = preference._profile_file(self.root)
        with preference._first_choice(path):
            self.cli("preference", "--answer", "Sim", "--apply", fails=True)
        self.assertFalse(path.with_suffix(".lock").exists())
        self.assertEqual(self.cli("preference", "--answer", "Não", "--apply")["status"], "no")
        self.assertFalse((self.root/".baliza").exists())

    def test_free_text_keeps_conditions_and_never_becomes_a_blanket_yes(self):
        text = "Sim, mas só o mapa. Não execute comandos como echo teste."
        with patch("subprocess.run", side_effect=AssertionError("texto não é comando")):
            self.cli("preference", "--answer", text)
            self.assertEqual(self.answer.read_text(encoding="utf8").strip(), text)
            saved = self.cli("preference")
            self.assertEqual((saved["status"], saved["answer"]), ("custom", text))
            self.cli("integrate", "--auto", "--apply", fails=True)
        self.assertFalse((self.root/MAP).exists())

    def test_first_answer_applies_only_map_and_allows_undo_with_no_sources_or_git(self):
        (self.root/"price.py").unlink()
        self.cli("preference", "--apply", fails=True)
        self.assertFalse(self.answer.exists())
        with patch("subprocess.run", side_effect=AssertionError("comando indevido")):
            choice = self.cli("preference", "--answer", "Sim", "--apply")
            self.assertTrue(choice["applied"])
            self.assertTrue(choice["integrated"])
            self.assertEqual(choice["files"], 0)
            self.assertTrue((self.root/MAP).is_file())
            self.assertTrue((self.root/RECEIPT).is_file())
            self.cli("integrate", "--undo", "--apply")
            self.assertFalse((self.root/MAP).exists())
            self.assertFalse((self.root/RECEIPT).exists())

    def test_first_answer_never_overwrites_a_saved_decision_or_runs_code(self):
        for i, answer in enumerate(("Não", "Depois", "Sim, mas só depois", "Sim")):
            root = self.project(str(i))
            (root/"test_price.py").write_text("raise AssertionError('unexpected execution')")
            with patch("subprocess.run", side_effect=AssertionError("comando indevido")):
                result = self.cli("preference","--answer",answer,"--apply",root=root)
            self.assertEqual(result["applied"],answer=="Sim")
            self.assertEqual((root/MAP).exists(),answer=="Sim")
            self.assertEqual((root/RECEIPT).exists(),answer=="Sim")
            self.assertEqual((root/"price.py").read_bytes(),SOURCE)
            self.cli("preference","--answer","Sim","--apply",root=root,fails=True)
            self.assertEqual(self.cli("preference",root=root)["answer"],answer)

    def test_first_answer_keeps_a_handwritten_map_and_reports_the_conflict(self):
        (self.root/MAP).parent.mkdir()
        (self.root/MAP).write_bytes(b"manual")
        self.cli("preference","--answer","sim","--apply",fails=True)
        self.assertEqual(self.cli("preference")["status"], "yes")
        self.assertEqual((self.root/MAP).read_bytes(),b"manual")
        self.assertFalse((self.root/RECEIPT).exists())

    def test_rejected_answer_does_not_destroy_previous_choice_or_manual_ignore_rules(self):
        self.cli("preference", "--answer", "Não")
        before = self.files()
        for invalid in ("   ", "á"*2100, "sim\x1f"):
            self.cli("preference", "--answer", invalid, fails=True)
            self.assertEqual(self.files(), before)
            self.assertEqual(self.cli("preference")["status"], "no")
        self.cli("preference", "--answer", "Sim")
        ignore = self.answer.parent/".gitignore"
        self.assertIn("integracao.txt", ignore.read_text(encoding="utf8"))
        ignore.write_bytes(b"# regra da equipe\n*.local\n")
        before = self.files()
        self.cli("preference", "--answer", "Só o mapa", fails=True)
        self.assertEqual(self.files(), before)

    def test_answer_is_per_project_and_reset_preserves_other_state(self):
        other = self.project("vizinho")
        self.cli("preference", "--answer", "Sim")
        self.assertEqual(self.cli("preference", root=other)["status"], "ask")
        self.cli("preference", "--answer", "Não", root=other)
        self.assertEqual(self.cli("preference")["status"], "yes")
        unrelated = self.root/".baliza"/"manual.txt"
        unrelated.write_bytes(b"preservar")
        self.cli("preference", "--reset")
        self.assertEqual(self.cli("preference")["status"], "ask")
        self.assertEqual(unrelated.read_bytes(), b"preservar")
        self.assertEqual(self.cli("preference", root=other)["status"], "no")

    def test_manual_answer_is_read_again_before_applying_previous_plan(self):
        self.answer.parent.mkdir(parents=True)
        self.answer.write_bytes(b"\xef\xbb\xbfSim\r\n")
        self.assertEqual(self.cli("preference")["status"], "yes")
        plan = self.cli("integrate", "--auto")
        self.assertEqual(plan["status"], "planned")
        self.answer.write_bytes("Não\r\n".encode("utf8"))
        before = self.files()
        self.cli(*plan["next"], fails=True)
        self.assertEqual(self.cli("preference")["status"], "no")
        self.assertEqual(self.files(), before)

    def test_revocation_during_planning_cancels_the_batch(self):
        self.cli("preference", "--answer", "Sim")
        original = self.files()

        def revoke(*args, **kwargs):
            result = generate(*args, **kwargs)
            self.answer.write_bytes(b"nao\n")
            return result

        with patch("baliza.integration.generate", side_effect=revoke):
            result = self.cli("integrate", "--auto", "--apply", fails=True)
        self.assertEqual(result["status"], "preference_changed")
        self.assertEqual(self.files(), {**original, PREFERENCE: b"nao\n"})

    def test_declining_later_does_not_prevent_undo_or_forget_the_refusal(self):
        self.cli("preference", "--answer", "Sim")
        self.assertFalse((self.root/MAP).exists())
        result = self.cli(*self.cli("integrate", "--auto")["next"])
        self.assertEqual(result["status"], "applied")
        self.assertTrue((self.root/MAP).is_file())
        self.cli("preference", "--answer", "Não")
        self.assertTrue((self.root/RECEIPT).is_file())
        self.cli("integrate", "--undo", "--apply")
        self.assertFalse((self.root/MAP).exists())
        self.assertEqual(self.cli("preference")["status"], "no")
        self.assertEqual((self.root/"price.py").read_bytes(), SOURCE)

    def test_invalid_manual_content_cannot_grant_permission(self):
        self.answer.parent.mkdir(parents=True)
        for raw in (b"", b" \r\n", b"sim\x00", b"sim\x1f", b"sim\xff"):
            with self.subTest(raw=raw):
                self.answer.write_bytes(raw)
                before = self.files()
                self.cli("integrate", "--apply", fails=True)
                self.assertEqual(self.files(), before)

    def test_linked_answer_can_neither_authorize_nor_overwrite_a_neighbor(self):
        self.answer.parent.mkdir(parents=True)
        neighbor = self.home/"vizinho.txt"
        neighbor.write_bytes(b"Sim\n")
        try:
            self.answer.symlink_to(neighbor)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"ambiente sem suporte a link simbólico: {exc}")
        self.cli("integrate", "--apply", fails=True)
        self.cli("preference", "--answer", "Não", fails=True)
        self.assertTrue(self.answer.is_symlink())
        self.assertEqual(neighbor.read_bytes(), b"Sim\n")
        self.assertFalse((self.root/MAP).exists())

    def test_hardlinked_answer_is_not_local_to_one_project(self):
        self.answer.parent.mkdir(parents=True)
        neighbor = self.home/"vizinho.txt"
        neighbor.write_bytes(b"Sim\n")
        self.answer.hardlink_to(neighbor)
        self.cli("integrate", "--auto", "--apply", fails=True)
        self.cli("preference", "--reset", fails=True)
        self.assertTrue(self.answer.samefile(neighbor))
        self.assertFalse((self.root/MAP).exists())
