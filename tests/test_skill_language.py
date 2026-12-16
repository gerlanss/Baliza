"""The shipped skill preserves the requested documentation language guidance."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from baliza import bundle, user_install
from baliza.install import SOURCE_SKILL


class SkillLanguage(unittest.TestCase):
    def test_installed_skill_contains_the_same_language_guidance(self):
        source = SOURCE_SKILL.read_bytes()
        installed = user_install.payload()["app/baliza/resources/SKILL.md"]
        self.assertEqual(installed, source)
        text = installed.decode("utf-8")
        self.assertIn("language the user explicitly requests", text)
        self.assertIn("language they use when no language is specified", text)
        self.assertIn("Do not translate unrelated existing content unless requested", text)
        self.assertIn("Never ask the person to type a command or an exact answer", text)
        self.assertIn("internally record the equivalent", text)
        self.assertIn("Do not automatically approve conditional or ambiguous answers", text)

    def test_markdown_bundle_asks_for_a_natural_answer(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "bundle"
            bundle.guide(root, output, "generic", None, True)
            text = (output / "BALIZA.md").read_text(encoding="utf-8")
            self.assertIn("response in their own words", text)
            self.assertIn("Never ask the person to type a command or an exact answer", text)
            self.assertIn("Do not approve ambiguous or conditional responses", text)
            self.assertIn("language explicitly requested by the person", text)


if __name__ == "__main__":
    unittest.main()
