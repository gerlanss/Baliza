"""Movimentos simulados, sem gravar fontes nem consultar pastas do projeto."""
from pathlib import Path
import unittest
from unittest.mock import patch

from baliza.move_notes import rewrite
from baliza.portable import Project


def apply(files, moves, edits=None, skipped=()):
    project = Project(Path.cwd(), snapshot=(dict(files), list(skipped)))
    with patch("builtins.open", side_effect=AssertionError("leitura fora do índice")):
        result = rewrite(project, moves, edits if edits is not None else {})
    assert project.files == files
    return result


class MoveNotes(unittest.TestCase):
    def test_docstrings_comments_original_keys_and_prior_import_edits(self):
        source = ('\ufeff"""Veja `src/old.py` e ./src/old.py."""\r\n'
                  'from src.old import pay  # usa src/old.py:27\r\n'
                  'class Serviço:\n    r"""Fonte: src/old.py"""\n'
                  '    async def preço(self): "See src/old.py"\r\n'
                  'x = "# See src/old.py"\n'
                  'def f():\n    return """src/old.py"""\n'
                  '# (src/old.py), src/old.py.')
        moved = "src/domain/payments/old.py"
        edited = source.replace("from src.old", "from src.domain.payments.old")
        files = {"src/old.py": "pass", "app.py": source, "tests/test_a.py": "import app\n"}
        edits = {"app.py": edited, "tests/test_a.py": "import app as client\n"}
        expected = edited.replace("src/old.py", moved).replace(f'"# See {moved}"', '"# See src/old.py"')
        expected = expected.replace(f'return """{moved}"""', 'return """src/old.py"""')
        self.assertEqual(apply(files, {"src/old.py": moved}, edits), {**edits, "app.py": expected})
        self.assertEqual(edits["app.py"], edited)

    def test_rebase_moved_sources_and_consumers_together(self):
        files = {
            "src/a.py": "# See ./b.py, ./c.py and ../main.ts\n# See b.py and src/b.py\n",
            "src/b.py": '"""./a.py"""\n',
            "src/c.py": "",
            "main.ts": "/* See ./src/a.py */\n// See src/b.py",
            "tests/test_a.py": "# See ../src/a.py",
        }
        result = apply(files, {"src/a.py": "src/x/y/z/a.py", "src/b.py": "src/x/b.py"})
        self.assertEqual(result, {
            "src/a.py": "# See ../../b.py, ../../../c.py and ../../../../main.ts\n"
                        "# See ../../b.py and src/x/b.py\n",
            "src/b.py": '"""./y/z/a.py"""\n',
            "main.ts": "/* See ./src/x/y/z/a.py */\n// See src/x/b.py",
            "tests/test_a.py": "# See ../src/x/y/z/a.py",
        })

    def test_script_literals_regex_templates_and_managed_markers(self):
        code = """const s = '/* See ./old.ts */';
const more = "// See ./old.ts";
const tpl = `a ${`// See ./old.ts`} b`;
const re = /[//] See old.ts /;
if (enabled) /[//] See old.ts /.test(s);
// baliza:links[aaa] Uses ./old.ts
// baliza:doc[bbb] See ./old.ts
"""
        manual = "/**\r\n * See ./old.ts.\n */\r\ns(); // Veja old.ts"
        updated = manual.replace("old.ts", "lib/deep/old.ts")
        for ext in ("js", "ts", "mjs", "cjs", "jsx", "tsx", "mts", "cts"):
            with self.subTest(ext=ext):
                path = "consumer." + ext
                files = {"old.ts": "", path: code + manual}
                self.assertEqual(apply(files, {"old.ts": "lib/deep/old.ts"}), {path: code + updated})

    def test_examples_urls_fragments_external_files_and_commands(self):
        no_change = """# See https://example.test/old.py ./old.py?format=json old.py#L1
# See /old.py //outside/old.py C:/old.py ../old.py
# See old.py.txt or old.py.bak and *.py
# baliza:links[old] Uses old.py
# baliza:doc[old] See old.py
# python -B old.py
# ```python
# See old.py
# ```
# Examples:
# See old.py
"""
        other = "\n# See https://example.test/old.py and old.py.\n"
        files = {"old.py": "", "consumer.py": no_change + other, "README.md": "See old.py",
                 "notes.txt": "old.py", "index.html": "<!-- old.py -->"}
        result = apply(files, {"old.py": "lib/old.py"})
        self.assertEqual(result, {"consumer.py": no_change + other.replace("and old.py", "and lib/old.py")})

    def test_ambiguous_sibling_case_generated_and_invalid_source_require_review(self):
        moves = {"old.py": "new/old.py"}
        for consumer, text, extra in (
            ("sub/user.py", "# See old.py", {"sub/old.py": ""}),
            ("sub/user.py", "# See old.py", {"sub/new/old.py": ""}),
            ("user.py", "# See OLD.py", {}),
            ("generated.py", "# DO NOT EDIT\n# See old.py", {}),
            ("user.py", "# See old.py\ndef f(", {}),
            ("user.ts", "/* old.py", {}),
            ("user.tsx", "const x = <p>// See old.py </p>;", {}),
        ):
            with self.subTest(consumer=consumer, text=text), self.assertRaises(ValueError):
                apply({"old.py": "", consumer: text, **extra}, moves)
        with self.assertRaises(ValueError):
            apply({"old.py": ""}, moves, skipped=["unreadable.py"])
        self.assertEqual(apply({"old.py": ""}, {}), {})

    def test_collisions_and_unrelated_invalid_file(self):
        files = {"old.py": "", "db/old.py": "", "bad.py": "def broken(\n# See another.py"}
        with self.assertRaises(ValueError):
            apply(files, {"old.py": "new/old.py", "db/old.py": "new/old.py"})
        self.assertEqual(apply(files, {"old.py": "new/old.py"}), {})
