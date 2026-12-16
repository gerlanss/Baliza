"""Planejamento em memória de movimentos entre pacotes Python."""
from pathlib import Path, PurePosixPath
import unittest
from unittest.mock import patch

from baliza.move_python import rewrite
from baliza.portable import Project
from baliza.source_links import graph


def project(files):
    return Project(Path.cwd(), snapshot=(dict(files), []))


class MovePython(unittest.TestCase):
    def checked(self, files, moves):
        original = project(files)
        with patch("builtins.open", side_effect=AssertionError("acesso externo")):
            changes = rewrite(original, moves)
        self.assertEqual(original.files, files)
        self.assertTrue(all(key in files and files[key] != text for key, text in changes.items()))
        result = {moves.get(p, p): changes.get(p, text) for p, text in files.items()}
        for target in moves.values():
            for folder in PurePosixPath(target).parents:
                if folder.parts and str(folder) != "src":
                    result.setdefault(f"{folder}/__init__.py", "")
        final = graph(project(result))
        for path, links in graph(original).items():
            self.assertEqual(final[moves.get(path, path)], {
                key: sorted(moves.get(item, item) for item in values)
                for key, values in links.items()
            })
        return changes

    def test_batch_direct_import_preserves_binding_alias_comments_and_tests(self):
        files = {
            "sales_price.py": "def price(): return 2\r\n",
            "sales_total.py": "# baliza:links[old] sales_price.py\r\n"
                              "import math, sales_price  # orçamento\r\n"
                              "def total(): return sales_price.price()",
            "src_ui.py": "nome = 'ação'; import sales_total as t, sales_price\nx = t.total()\n",
            "tests/test_sales.py": "from  sales_price  import (\r\n    price as valor,  # teste\r\n)\r\n"
                                   "def test_price():\r\n    import sales_total\r\n    assert valor() == 2\r\n",
            "view.ts": "const note = 'sales_price';",
        }
        moves = {"sales_price.py": "sales/sales_price.py", "sales_total.py": "sales/sales_total.py"}
        changes = self.checked(files, moves)
        self.assertEqual(changes, {
            "sales_total.py": files["sales_total.py"].replace(", sales_price ", ", sales.sales_price as sales_price "),
            "src_ui.py": "nome = 'ação'; import sales.sales_total as t, sales.sales_price as sales_price\nx = t.total()\n",
            "tests/test_sales.py": files["tests/test_sales.py"].replace("from  sales_", "from  sales.sales_")
                                   .replace("import sales_total", "import sales.sales_total as sales_total"),
        })

    def test_relative_imports_with_different_depths_and_unchanged_peers(self):
        files = {
            "clinic/__init__.py": "",
            "clinic/config.py": "TAX = 2\n",
            "clinic/billing_price.py": "from . import config\nfrom .billing_tax import tax\n",
            "clinic/billing_tax.py": "from .config import TAX\ntax = TAX\n",
            "clinic/billing_summary.py": "from . import billing_price as price, billing_tax\n",
            "clinic/view.py": "from .billing_summary import price\n",
            "clinic/sub/__init__.py": "",
            "clinic/sub/report.py": "from .. import billing_price as p\n",
            "cli.py": "import clinic.billing_price as p\nfrom clinic import billing_summary\n",
        }
        moves = {"clinic/billing_price.py": "clinic/billing/cost/billing_price.py",
                 "clinic/billing_tax.py": "clinic/billing/cost/billing_tax.py",
                 "clinic/billing_summary.py": "clinic/billing/billing_summary.py"}
        self.assertEqual(self.checked(files, moves), {
            "clinic/billing_price.py": "from ... import config\nfrom .billing_tax import tax\n",
            "clinic/billing_tax.py": "from ...config import TAX\ntax = TAX\n",
            "clinic/billing_summary.py": "from .cost import billing_price as price, billing_tax\n",
            "clinic/view.py": "from .billing.billing_summary import price\n",
            "clinic/sub/report.py": "from ..billing.cost import billing_price as p\n",
            "cli.py": "import clinic.billing.cost.billing_price as p\nfrom clinic.billing import billing_summary\n",
        })

    def test_src_layout_and_utf8_offsets_do_not_modify_strings_or_comments(self):
        files = {"src/loja/__init__.py": "",
                 "src/loja/preço_lista.py": "total = 5\n",
                 "tests/test_preço.py": "\ufeff# coding: utf-8\n# from loja import preço_lista\n"
                                       "nome = 'loja.preço_lista'; from loja.preço_lista import total\n"}
        changes = self.checked(files, {"src/loja/preço_lista.py": "src/loja/preços/preço_lista.py"})
        self.assertEqual(changes, {"tests/test_preço.py": files["tests/test_preço.py"].replace(
            "from loja.preço_lista", "from loja.preços.preço_lista")})

    def test_no_edits_if_relative_import_stays_local(self):
        files = {"pkg/__init__.py": '"""Pacote."""\n# baliza:links[hash] texto\n',
                 "pkg/one.py": "from . import two", "pkg/two.py": "x = 1"}
        self.assertEqual(self.checked(files, {"pkg/one.py": "pkg/new/one.py", "pkg/two.py": "pkg/new/two.py"}), {})
        self.assertEqual(rewrite(project(files), {}), {})

    def test_unsafe_imports_abort_whole_batch(self):
        for consumer in (
                "import clinic.billing_price",
                "from clinic import billing_price, config",
                "from clinic.billing_price import *",
                "from importlib import import_module as load\nload('clinic.billing_price')",
                "import importlib as il\nil.import_module(get_name())",
                "__import__(name)",
                "import clinic\nclinic.billing_price.foo()",
                "import clinic as c\nc.billing_price.foo()",
                "import billing_price",
                "from unittest.mock import patch\npatch('clinic.billing_price.price')",
                "load = __import__\nload('clinic.billing_price')",
                "from clinic import billing",
                "import sys\nsys.path.insert(0, 'clinic')",
                "from clinic.billing_price import (",
        ):
            with self.subTest(consumer=consumer), self.assertRaises(ValueError):
                files = {"clinic/__init__.py": "", "clinic/billing_price.py": "value=1",
                         "clinic/config.py": "", "view.py": consumer}
                rewrite(project(files), {"clinic/billing_price.py": "clinic/billing/billing_price.py"})

    def test_ambiguous_roots_and_new_package_shadows_dependency(self):
        for files in (
                {"src/sales_price.py": "", "app.py": "import sales_price"},
                {"sales_price/__init__.py": "", "app.py": "import sales_price"},
                {"sales.py": ""}, {"sales/__init__.py": "started = True"},
                {"app.py": "import sales"}, {"app.py": "from sales import price"},
                {"app.py": "from sales.external import price"},
                {"app.py": "# coding: latin-1\nimport sales_price"},
                {"sales/sales_price.py": ""}, {"SALES/SALES_PRICE.PY": ""},
        ):
            with self.subTest(files=files), self.assertRaises(ValueError):
                rewrite(project({**files, "sales_price.py": ""}), {"sales_price.py": "sales/sales_price.py"})

    def test_rejects_partial_inventory_and_package_attribute_shadowing(self):
        inputs = {"pkg/__init__.py": "price = 42", "pkg/price.py": "price = 3",
                  "app.py": "from pkg import price"}
        with self.assertRaises(ValueError):
            rewrite(project(inputs), {"pkg/price.py": "pkg/sales/price.py"})
        partial = Project(Path.cwd(), snapshot=({"price.py": "x=1"}, ["reader.py"]))
        with self.assertRaises(ValueError):
            rewrite(partial, {"price.py": "sales/price.py"})

    def test_executable_generated_resource_and_invalid_sources_are_refused(self):
        for text in (
                "#!/usr/bin/python\npass", "if __name__ == '__main__': main()", "print(42)", "result = main()",
                "from pathlib import Path\nDATA = Path(__file__).parent / 'a.json'",
                "def data(): return __package__", "from .unresolved import y",
                "# @generated\ndef price(): pass", "def f(:", "return 1",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                rewrite(project({"sales_price.py": text}), {"sales_price.py": "sales/sales_price.py"})

    def test_invalid_or_unconfined_moves(self):
        for source, target in (
                ("price.py", "sales/other.py"), ("price.py", "price.py"), ("price.py", "../price.py"),
                ("price.py", "/outside/price.py"), ("price.py", "bad-name/price.py"),
                ("price.py", "import/price.py"), ("price.py", "json/price.py"),
                ("price.py", "foo\\sales/price.py"), ("price.js", "sales/price.js"),
                ("test_price.py", "sales/test_price.py"), ("__init__.py", "sales/__init__.py"),
                ("pkg/price.py", "pkg/sales/price.py"), ("__main__.py", "sales/__main__.py"),
        ):
            with self.subTest(source=source, target=target), self.assertRaises(ValueError):
                rewrite(project({source: "pass"}), {source: target})
