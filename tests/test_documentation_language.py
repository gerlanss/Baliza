"""Generated annotation languages preserve integration receipts and undo."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import onboarding, preference
from baliza.__main__ import main
from baliza.code_docs import annotate
from baliza.portable import Project
from baliza.project_map import generate


class DocumentationLanguage(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()
        self.source = self.root / "service.py"
        self.original = b"def calculate(value):\n    return value + 1\n"
        self.source.write_bytes(self.original)
        preference.update(self.root, answer="sim")

    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(self.root), *args])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def test_annotations_use_selected_language_and_remain_idempotent(self):
        pt = annotate("service.py", self.original, language="pt")
        en = annotate("service.py", self.original, language="en")
        self.assertIn("O módulo define".encode(), pt)
        self.assertIn(b"The module defines calculate.", en)
        self.assertEqual(en, annotate("service.py", en, language="en"))
        self.assertIn(b"The module defines", annotate("service.py", pt, language="en"))

    def test_english_role_and_default_export_are_translated(self):
        py = b"def check(value):\n    if not value:\n        raise ValueError()\n"
        self.assertIn(b"check raises an exception if not value.",
                      annotate("check.py", py, responsibility=True, language="en"))
        js = b"export default function Home() { return 1; }\n"
        self.assertIn(b"Exports Home (default).", annotate("home.js", js, language="en"))

    def test_english_annotations_do_not_translate_names_or_conditions(self):
        py = b"def check(value, e, other):\n    if value == e == other:\n        raise ValueError()\n"
        note = annotate("check.py", py, responsibility=True, language="en")
        self.assertIn(b"check raises an exception if value == e == other.", note)
        definitions = b"def a(): pass\ndef e(): pass\ndef z(): pass\n"
        note = annotate("names.py", definitions, language="en")
        self.assertIn(b"The module defines a, e and z.", note)

    def test_english_receipt_survives_sync_and_undo(self):
        self.cli("integrate", "--annotate", "service.py", "--language", "en", "--apply")
        self.assertIn(b"The module defines calculate.", self.source.read_bytes())
        self.assertIn(b"# Project map", (self.root / "docs/BALIZA.md").read_bytes())
        receipt = self.root / ".baliza/integration/last.json"
        self.assertEqual(json.loads(receipt.read_bytes())["documentation"], "1.0.0-en")
        (self.root / "caller.py").write_text(
            "from service import calculate\ndef call(): return calculate(1)\n", encoding="utf8"
        )
        self.cli("maintain", "--apply")
        self.assertIn(b"The module defines calculate.", self.source.read_bytes())
        (self.root / "more.py").write_text("def extra(): pass\n", encoding="utf8")
        self.assertEqual(self.cli("sync", "--apply")["status"], "updated")
        self.assertIn(b"# Project map", (self.root / "docs/BALIZA.md").read_bytes())
        self.cli("integrate", "--undo", "--apply")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_implicit_english_plan_preserves_language_in_next_command(self):
        plan = self.cli("integrate", "--language", "en")
        self.assertIn("--language", plan["next"])
        self.assertIn("en", plan["next"])
        self.cli(*plan["next"])
        receipt = self.root / ".baliza/integration/last.json"
        self.assertEqual(json.loads(receipt.read_bytes())["documentation"], "1.0.0-en")

    def test_portuguese_receipt_survives_sync_and_undo(self):
        self.cli("integrate", "--annotate", "service.py", "--language", "pt", "--apply")
        self.assertIn("O módulo define".encode(), self.source.read_bytes())
        self.assertIn(b"# Mapa do projeto", (self.root / "docs/BALIZA.md").read_bytes())
        receipt = self.root / ".baliza/integration/last.json"
        self.assertEqual(json.loads(receipt.read_bytes())["documentation"], "0.9.0")
        (self.root / "more.py").write_text("def extra(): pass\n", encoding="utf8")
        self.assertEqual(self.cli("sync", "--apply")["status"], "updated")
        self.cli("integrate", "--undo", "--apply")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_onboarding_language_requires_clear_affirmation(self):
        for answer, expected in (("Yes", b"# Project map"), ("yes please", b"# Project map"),
                                 ("yes, integrate Baliza", b"# Project map"),
                                 ("Sim", b"# Mapa do projeto")):
            with self.subTest(answer=answer), TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                (root / "source.py").write_bytes(self.original)
                onboarding.decide(root, answer)
                self.assertIn(expected, (root / "docs/BALIZA.md").read_bytes())
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
                    code = main(["--root", str(root), "integrate", "--auto", "--apply"])
                self.assertEqual(code, 0, err.getvalue())
                self.assertIn(expected, (root / "docs/BALIZA.md").read_bytes())
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            onboarding.respond(root, "yes, but wait")
            self.assertFalse((root / "docs/BALIZA.md").exists())

    def test_explicit_language_overrides_preexisting_receipt(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / "source.py").write_bytes(self.original)
            onboarding.decide(root, "Yes")
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
                code = main(["--root", str(root), "integrate", "--language", "pt", "--apply"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn(b"# Mapa do projeto", (root / "docs/BALIZA.md").read_bytes())

    def test_english_map_does_not_translate_identifiers(self):
        source = self.root / "mapa_do_projeto.py"
        source.write_text("def onde_revisar_tamanho(): pass\n", encoding="utf8")
        self.cli("integrate", "--language", "en", "--apply")
        result = (self.root / "docs/BALIZA.md").read_text(encoding="utf8")
        self.assertIn("mapa_do_projeto.py", result)
        self.assertIn("onde_revisar_tamanho", result)
        self.assertIn("## Where to start", result)

    def test_english_responsibility_preserves_symbol_names(self):
        (self.root / "caller.py").write_text(
            "from service import calculate\n"
            "def chama_mais(valor):\n    return calculate(valor)\n", encoding="utf8")
        self.cli("integrate", "--language", "en", "--apply")
        result = (self.root / "docs/BALIZA.md").read_text(encoding="utf8")
        self.assertIn("chama_mais", result)
        self.assertIn("calculate", result)
        self.assertIn("is called by chama_mais", result)

    def test_english_map_keeps_untranslated_finding_evidence(self):
        project = Project(self.root, persist=False)
        finding = dict(path="service.py", line=1, confidence="high", rule="example",
                       note="Revise campo_mais_e_item em service.py.", related=[], key="example")
        with patch("baliza.project_map.review.audit", return_value=[finding]):
            result = generate(project, project.overview(), [], language="en").decode()
        self.assertIn("Revise campo_mais_e_item em service.py.", result)

    def test_english_finding_preserves_comparison_and_identifiers(self):
        project = Project(self.root, persist=False)
        finding = dict(path="service.py", line=1, confidence="high",
                       rule="regra_repetida_na_interface",
                       note="A comparação custo_e_taxa>limite_mais também aparece em calcula_mais. Avalie compartilhar a regra.",
                       related=[], key="example")
        with patch("baliza.project_map.review.audit", return_value=[finding]):
            result = generate(project, project.overview(), [], language="en").decode()
            portuguese = generate(project, project.overview(), [], language="pt").decode()
        self.assertIn("The comparison custo_e_taxa>limite_mais also appears in calcula_mais.", result)
        self.assertIn("Consider sharing the rule.", result)
        self.assertIn(finding["note"], portuguese)
