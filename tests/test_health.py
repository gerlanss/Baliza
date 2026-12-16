"""Indicadores estáticos sob demanda, sem executar o código examinado."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
from textwrap import dedent
import unittest
from unittest.mock import patch

from baliza.__main__ import main
from baliza.health import health, render
from baliza.index import collect
from baliza.manifest import load


class Health(unittest.TestCase):
    def setUp(self):
        Path("build").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir="build")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.put("shop/__init__.py", "from .orders import save as place\n")
        self.put("shop/orders.py", "def save(value): return value\n")
        self.put("payment/__init__.py", "from shop import place\ndef pay(value): return place(value)\n")
        self.put("web/__init__.py", "from payment import pay\ndef post(value): return pay(value)\n")
        self.put("tests/test_orders.py", "from shop import place\n")
        self.put("architecture.json", json.dumps({"schema": 1, "modules": [
            dict(name=name, root=name, entry=name + "/__init__.py", public=[symbol],
                 tests=["tests"], responsibility="Exemplo.", depends=depends)
            for name, symbol, depends in (("shop", "place", []), ("payment", "pay", ["shop"]),
                                         ("web", "post", ["payment", "shop"]))]}))
        self.man = load(self.root)

    def put(self, path, source):
        file = self.root / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(dedent(source), encoding="utf-8")

    def baseline(self):
        for args in (("init", "-q"), ("add", "."), ("commit", "-qm", "base")):
            subprocess.run(["git", "-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=unused", *args],
                           cwd=self.root, check=True, capture_output=True)

    def test_growth_public_alias_and_transitive_impact(self):
        self.put("shop/internal.py", "def save(value): return value\n")
        self.baseline()
        new = """\
            def save(value):
                if value < 0:
                    raise ValueError()
                return value
        """
        self.put("shop/orders.py", new)
        self.put("shop/internal.py", new)
        self.put("shop/added.py", new)
        index = collect(self.man)
        data = health(self.man, index)
        self.assertTrue(data["revision"])
        public, private = data["growth"]
        self.assertTrue(public["public"])
        self.assertFalse(private["public"])
        self.assertEqual(public["path"], "shop/orders.py")
        self.assertEqual((public["delta_lines"], public["delta_decisions"]), (3, 1))
        impact, = data["impact"]
        self.assertEqual(impact["module"], "shop")
        self.assertEqual(impact["dependents"], ["payment", "web"])
        self.assertIn("shop/orders.py:1", render(data))
        self.assertIn("pública", render(data))
        bounded = health(self.man, index, limit=1)
        self.assertEqual(bounded["growth"], [public])
        self.assertEqual(bounded["totals"]["growth"], 2)
        self.assertEqual(bounded["impact"][0]["count"], 2)
        self.assertEqual(len(bounded["impact"][0]["dependents"]), 1)

    def test_static_dependencies_test_imports_and_incomplete_index(self):
        self.put("tests/test_orders.py", """\
            import shop as s
            from shop import place
            from shop.orders import save
            from shop import _private
            raise AssertionError("nunca executar")
        """)
        self.put("shop/broken.py", "def bad(\n")
        data = health(self.man, collect(self.man))
        self.assertIsNone(data["revision"])
        self.assertIn("indisponível", render(data))
        self.assertEqual(data["skipped"][0]["path"], "shop/broken.py")
        self.assertEqual([row["imported"] for row in data["private_tests"]], ["shop._private", "shop.orders.save"])
        self.assertIn("tests/test_orders.py", render(data))
        modules = {row["module"]: row for row in data["coupling"]}
        self.assertEqual(modules["web"]["imports"], ["payment"])
        self.assertEqual(modules["web"]["declared"], 2)
        self.assertEqual(modules["shop"]["incoming"], 1)
        self.assertEqual(json.loads(json.dumps(data)), data)

    def test_guard_locations_and_dispatch_are_not_double_counted(self):
        self.put("shop/orders.py", """\
            def save(action, value):
                if action == 'pay':
                    if value["cents"] < 0:
                        raise ValueError("texto reservado")
                    return value
                elif action == 'cancel':
                    if value["cents"] < 0:
                        raise ValueError("texto reservado")
                    return -value
        """)
        index = collect(self.man)
        with patch("baliza.health.git", side_effect=AssertionError), \
                patch("baliza.health.analyze_source", side_effect=AssertionError):
            data = health(self.man, index, base=None)
        row, = data["concentration"]
        self.assertEqual(row["symbol"], "save")
        group, = data["repeated_guards"]
        self.assertEqual(group["count"], 2)
        self.assertEqual(group["fields"], ["cents"])
        self.assertEqual([op["line"] for op in group["examples"]], [3, 7])
        self.assertNotIn("texto reservado", json.dumps(data))
        self.assertIn("shop/orders.py:7", render(data))
        self.assertFalse((self.root / ".baliza").exists())

    def test_ambiguous_scope_invalid_base_and_deletion(self):
        self.put("shop/old.py", "pass\n")
        self.baseline()
        (self.root / "shop/old.py").unlink()
        self.put("shop/orders.py", "def save(): pass\ndef save():\n    return 2\n")
        index = collect(self.man)
        data = health(self.man, index)
        self.assertEqual(data["growth"], [])
        self.assertIn("shop/old.py", data["impact"][0]["changes"])
        data = health(self.man, index, base="missing")
        self.assertIsNone(data["revision"])
        self.assertEqual(data["impact"], [])
        self.assertIn("indisponível", render(data))
        with self.assertRaises(ValueError):
            health(self.man, index, limit=0)

    def test_reused_validator_and_different_predicates_are_not_duplicate_logic(self):
        self.put("shop/orders.py", """\
            def save(row):
                validate(row)
                ensure_ready(row)
                if row["state"] != "open":
                    raise ValueError()
            def cancel(row):
                ensure_ready(row)
                if row["state"] != "closed":
                    raise ValueError()
        """)
        data = health(self.man, collect(self.man), base=None)
        self.assertEqual(data["repeated_guards"], [])

    def test_cycle_terminates_even_when_a_file_cannot_be_compared(self):
        self.put("shop/orders.py", "from web import post\ndef bad(\n")
        self.baseline()
        self.put("shop/orders.py", "from web import post\ndef save(value): return post(value)\n")
        data = health(self.man, collect(self.man))
        self.assertEqual(data["growth"], [])
        self.assertEqual(data["impact"][0]["dependents"], ["payment", "web"])
        self.assertEqual(data["skipped"], [dict(path="shop/orders.py", reason="base não analisável")])

    def test_cli_defaults_and_bounded_text_agree_with_json(self):
        self.put("tests/test_orders.py", "from shop.orders import save\n")
        args = ["--root", str(self.root), "health"]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main([*args, "--json"]), 0)
            data = json.loads(output.getvalue())
        self.assertEqual((data["base"], data["limit"]), ("HEAD", 10))
        self.assertEqual(data["private_tests"][0]["imported"], "shop.orders.save")
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(args), 0)
            self.assertEqual(output.getvalue(), render(data) + "\n")
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main([*args, "--limit", "1", "--base", "other", "--format", "text"]), 0)
            self.assertIn("1 de 3", output.getvalue())
