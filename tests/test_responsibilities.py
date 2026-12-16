"""Evidências de responsabilidades e resumos opcionais para o agente."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from baliza.code_docs import annotate
from baliza.manifest import load
from baliza.portable import Project
from baliza.responsibilities import audit, describe


class Responsibilities(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def project(self, files):
        return Project(self.root, snapshot=(files, []))

    def test_definition_dependency_test_and_indirect_contract(self):
        p = self.project({
            "rules.ts": "export function settle(n:number) { return n; }",
            "api.ts": "import { settle } from './rules';\nexport function pay(n:number) { return settle(n); }",
            "tests/api.test.ts": "import { settle } from '../rules';\nsettle(10);",
            "sales.sema": "module loja.sales {\n task charge {\n typescript: src.pay\n }\n}\n",
        })
        result = describe(p, "rules.ts")
        self.assertIn("settle recebe chamadas de pay", result["summary"])
        self.assertEqual({r["kind"]: (r["path"], r["line"]) for r in result["evidence"]},
                         {"definition": ("rules.ts", 1), "consumer": ("api.ts", 2),
                          "test": ("tests/api.test.ts", 2), "caller_contract": ("sales.sema", 3)})
        self.assertEqual(result["signals"]["consumers"], 1)
        self.assertEqual(result["signals"]["tests"], 1)
        action = describe(p, "api.ts")
        self.assertIn("loja.sales.charge", action["summary"])
        self.assertIn("Chama settle", action["summary"])
        self.assertEqual(action["signals"]["dependencies"], 1)

    def test_route_and_file_without_named_functions(self):
        page = "src/app/items/[id]/page.tsx"
        p = self.project({page: "export default function Items(){ return null; }",
                          "package.json": '{"dependencies":{"next":"1"}}', "misc.ts": "// sem função\n"})
        self.assertIn("/items/{id}", describe(p, page)["summary"])
        self.assertEqual(describe(p, page)["signals"]["routes"], 1)
        self.assertIsNone(describe(p, "misc.ts")["signals"]["owner"])
        self.assertEqual(describe(p, "misc.ts")["evidence"], [])

    def test_declared_module_loaded_once_and_invalid_metadata_ignored(self):
        files = {"sale/__init__.py": "def pay(): pass", "sale/calc.py": "", "tests/test_sale.py": ""}
        for path, source in files.items():
            file = self.root / path
            file.parent.mkdir(exist_ok=True)
            file.write_text(source, encoding="utf-8")
        manifest = self.root / "architecture.json"
        module = dict(name="sale", root="sale", entry="sale/__init__.py", public=["pay"],
                      tests=["tests/test_sale.py"], responsibility="Apura o total da venda.")
        manifest.write_text(json.dumps(dict(schema=1, modules=[module])), encoding="utf-8")
        p = self.project(files)
        with patch("baliza.responsibilities.load", wraps=load) as reader:
            self.assertIn("Apura o total", describe(p, "sale/calc.py")["summary"])
            self.assertEqual(describe(p, "sale/__init__.py")["signals"]["module"], "sale")
            self.assertIsNone(describe(p, "tests/test_sale.py")["signals"]["module"])
            reader.assert_called_once()
        manifest.write_text("{}", encoding="utf-8")
        self.assertIsNone(describe(self.project(files), "sale/calc.py")["signals"]["module"])

    def test_repeated_comparison_requires_independent_consumer_and_exact_rule(self):
        service = "export function settle(paid:number,total:number){\n if (paid - total > 0.01) return false;\n}"
        ui = "const tooMuch = paid - total > 0.01;\n"
        files = {"rules.ts": service, "pay.tsx": ui,
                 "api.ts": "import {settle} from './rules';\nsettle(10,20);"}
        p = self.project(files)
        with patch("baliza.responsibilities.facts", side_effect=AssertionError("releitura")):
            row, = audit(p)
        self.assertEqual(row["rule"], "regra_repetida_na_interface")
        self.assertEqual(row["path"], "pay.tsx")
        self.assertEqual(row["related"][0]["line"], 2)
        self.assertIn("settle", row["note"])
        shifted, = audit(self.project({**files, "pay.tsx": "\n" + ui, "rules.ts": "\n" + service}))
        self.assertEqual(row["key"], shifted["key"])
        no_semi, = audit(self.project({**files, "pay.tsx": ui.replace(";", "") + "const pay = false;"}))
        self.assertEqual(row["key"], no_semi["key"])
        for change in ({"api.ts": ""}, {"pay.tsx": ui.replace("0.01", "0.02")},
                       {"pay.tsx": "// " + ui}, {"pay.tsx": "// @generated\n" + ui},
                       {"pay.tsx": "", "pay.test.tsx": ui}, {"pay.tsx": 'const msg="' + ui.strip() + '";'}):
            self.assertEqual(audit(self.project({**files, **change})), [])
        self.assertEqual(audit(self.project({
            **files, "discounts.ts": service.replace("settle", "apply"),
            "cart.ts": "import {apply} from './discounts';\napply(10,20);"
        })), [])

    def test_client_write_requires_pragma_import_and_operation(self):
        code = ("// cabeçalho\n'use client';\nimport { prisma } from '@/lib/prisma';\n"
                "export function save() { return prisma.order.create({data:{}}); }")
        row, = audit(self.project({"save.tsx": code}))
        self.assertEqual(row["rule"], "persistencia_na_interface")
        self.assertEqual((row["line"], row["related"][0]["line"]), (4, 3))
        for old, new in (("use client", "use server"), ("create", "findUnique"), ("@/lib/prisma", "fake")):
            self.assertEqual(audit(self.project({"save.tsx": code.replace(old, new)})), [])

    def test_concentration_counts_different_sema_modules_only(self):
        files = {"service.ts": "".join(f"export function fn{i}() {{}}\n" for i in range(3))}
        for i in range(3):
            files[f"{i}.sema"] = f"module shop.area{i} {{\n task op{i} {{\n typescript: src.fn{i}\n }}\n}}\n"
        row, = audit(self.project(files))
        self.assertEqual(row["rule"], "responsabilidades_concentradas")
        self.assertEqual(row["confidence"], "medium")
        self.assertEqual(len(row["related"]), 3)
        self.assertEqual(audit(self.project({**files, "2.sema": files["2.sema"].replace("area2", "area1")})), [])


class ResponsibilityDocs(unittest.TestCase):
    def test_richer_comment_preserves_bytes_and_legacy_mode(self):
        for path, source, expected in (
            ("bill.ts", "export function pay(state) {\n if (!state.valid) return {ok:false,code:'abc'};\n}",
             "pay retorna ok=false se !state.valid."),
            ("db.ts", "export function add() { return prisma.$transaction([]); }", "prisma.$transaction"),
            ("money.js", "export function money() { return Intl.NumberFormat('pt-BR'); }", "Intl.NumberFormat"),
            ("lib.go", "package lib\nfunc inner() {}\nfunc Run() { inner() }\n", "Run chama inner."),
            ("app.rs", "fn inner() {}\npub fn run() { inner(); }\n", "run chama inner."),
            ("job.py", "def _task(): pass\ndef run(): return _task()\n", "run chama _task."),
            ("check.py", "def run(user):\n    if not user:\n        raise ValueError('abc')\n",
             "run lança exceção se not user."),
        ):
            with self.subTest(path=path):
                before = source.replace("\n", "\r\n").encode("utf-8-sig")
                legacy = annotate(path, before)
                result = annotate(path, before, responsibility=True)
                footer = result.decode().splitlines()[-1]
                self.assertTrue(result.startswith(before))
                self.assertIn(expected, footer)
                self.assertNotIn("abc", footer)
                self.assertLessEqual(len(footer), 120)
                self.assertEqual(result, annotate(path, legacy, responsibility=True))
                self.assertEqual(result, annotate(path, result, responsibility=True))
                self.assertEqual(legacy, annotate(path, result))
                with self.assertRaisesRegex(ValueError, "editada"):
                    edited = result.replace(footer.encode(), footer.encode() + b" !!")
                    annotate(path, edited, responsibility=True)

    def test_ambiguous_or_literal_operation_falls_back_to_names(self):
        for path, source in (
            ("a.js", b"export function foo(ok) { if (!ok) return {ok:false || ok}; }"),
            ("a.js", b"export function foo(ok) { if (!ok) return {ok:false, ...extra}; }"),
            ("a.js", b"export function foo(ok) { if (!ok) return {ok:false, 'ok':true}; }"),
            ("a.js", b"export function foo(ok) { if (!ok) return\n{ok:false}; }"),
            ("a.js", b"export function foo(ok) { if (typeof ok) return {ok:false}; }"),
            ("a.js", b"export function foo(a) { return a.map(n => {if (!n) return {ok:false};}); }"),
            ("a.ts", b"export function foo() { return 'prisma.$transaction([])'; }"),
            ("a.js", b"function inner() {}\nexport function foo(obj) { return obj.inner(); }"),
            ("a.py", b"def foo(token):\n    if token == 'secret': return False\n"),
        ):
            self.assertEqual(annotate(path, source, responsibility=True), annotate(path, source))
