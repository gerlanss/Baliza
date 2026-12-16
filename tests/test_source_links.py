"""Relações por caminho no conteúdo em memória do Project."""
from pathlib import Path
import unittest
from unittest.mock import patch

from baliza.portable import Project
from baliza.source_links import graph


def links(files):
    project = Project(Path.cwd(), snapshot=(files, []))
    with patch("builtins.open", side_effect=AssertionError("leitura fora do índice")):
        result = graph(project)
    assert list(result) == sorted(project.records)
    return result


class SourceLinks(unittest.TestCase):
    def test_python_imports_by_package_and_reverse_links(self):
        result = links({
            "store/__init__.py": "from .pricing import quote",
            "store/pricing.py": "raise RuntimeError('não executar')\ndef quote(): pass",
            "store/cart/__init__.py": "from . import summary",
            "store/cart/summary.py": "from .. import pricing as p\nfrom ..pricing import quote",
            "cli.py": "import store.pricing as p, store.cart\nfrom store import pricing",
            "main.py": "from store import quote",
            "tests/test_cart.py": "from store.cart import summary",
            "test_unit.py": "def test_price():\n    from store import pricing",
            "spec/prices.py": "from store.pricing import *",
        })
        self.assertEqual(result["store/pricing.py"], {
            "imports": [],
            "used_by": ["cli.py", "store/__init__.py", "store/cart/summary.py"],
            "tests": ["spec/prices.py", "test_unit.py"],
        })
        self.assertEqual(result["store/cart/summary.py"]["tests"], ["tests/test_cart.py"])
        self.assertEqual(result["store/cart/__init__.py"]["imports"], ["store/cart/summary.py"])
        self.assertEqual(result["cli.py"]["imports"], ["store/cart/__init__.py", "store/pricing.py"])
        self.assertEqual(result["main.py"]["imports"], ["store/__init__.py"])

    def test_python_src_namespace_and_ambiguity(self):
        result = links({
            "src/shop/bill.py": "from . import charges\nfrom ... import root",
            "src/shop/charges.py": "",
            "shop/charges.py": "",
            "tax.py": "",
            "tax/__init__.py": "",
            "local/__init__.py": "",
            "src/local/item.py": "",
            "root.py": "",
            "main.py": "from shop import bill, charges\nimport shop.charges, tax\nfrom local import item",
        })
        self.assertEqual(result["main.py"]["imports"], ["src/shop/bill.py"])
        self.assertEqual(result["src/shop/bill.py"]["imports"], ["src/shop/charges.py"])

    def test_no_links_from_bare_calls_literals_invalid_sources_or_self(self):
        result = links({
            "shop/bill.py": "def quote(): pass",
            "main.py": "import main, bill\nquote()\n# import shop.bill\ns = 'import shop.bill'",
            "broken.py": "import shop.bill\ndef incomplete(",
            "other.go": "package other\nfunc quote() {}",
            "use.go": "package other\nfunc call() { quote() }",
        })
        for row in result.values():
            self.assertEqual(row, dict(imports=[], used_by=[], tests=[]))

    def test_web_uses_resolved_imports_and_skips_comments_and_literals(self):
        result = links({
            "tsconfig.json": '{"compilerOptions":{"paths":{"@/*":["./src/*"]}}}',
            "src/bill.ts": "export const rate = 1",
            "main.ts": "import {rate} from '@/bill';\nexport {rate} from './src/bill.js';",
            "api.js": "const bill = require('./src/bill');",
            "api.spec.ts": "import './src/bill';",
            "ignored.js": """// import './src/bill';
                /* export * from './src/bill'; */
                const text = "import './src/bill';";
                const example = `import './src/bill';`;""",
        })
        self.assertEqual(result["src/bill.ts"], dict(imports=[], used_by=["api.js", "main.ts"],
                                                    tests=["api.spec.ts"]))
        self.assertEqual(result["main.ts"]["imports"], ["src/bill.ts"])
        self.assertNotIn("tsconfig.json", result)

    def test_html_local_scripts_and_stylesheets_only(self):
        result = links({
            "pages/index.html": """<LINK rel="alternate Stylesheet" href="../style.css?v=1">
                <script type="module" src="/app.js#top"></script>
                <script src="../app.js"></script>
                <!-- <script src="ignored.js"></script> -->
                <script>let sample = '<link rel="stylesheet" href="other.css">'</script>
                <script src="//example.org/pages/ignored.js"></script>
                <script src="https://example.org/pages/ignored.js"></script>
                <script src="https://["></script>
                <link rel="preload" href="other.css"><script src="ignored.js" """,
            "app.js": "",
            "style.css": "",
            "pages/ignored.js": "",
            "pages/other.css": "",
        })
        self.assertEqual(result["pages/index.html"]["imports"], ["app.js", "style.css"])
        self.assertEqual(result["style.css"]["used_by"], ["pages/index.html"])

    def test_html_respects_base(self):
        result = links({
            "index.html": '<base href="static/"><script src="a%20b.js"></script>',
            "static/sub/home.html": '<base href=".."><script src="a%20b.js"></script>',
            "test/index.html": '<base href="//outside/"><script src="/static/a%20b.js"></script>',
            "static/a b.js": "",
        })
        self.assertEqual(result["static/a b.js"], dict(imports=[], tests=[],
                                                      used_by=["index.html", "static/sub/home.html"]))
