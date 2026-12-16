"""The summary is optional and does not replace manually written documentation."""
import ast
import unittest

from baliza.code_docs import annotate


class CodeDocs(unittest.TestCase):
    def checked(self, path, source):
        updated = annotate(path, source)
        self.assertEqual(annotate(path, updated), updated)
        self.assertTrue(updated.startswith(source))
        self.assertEqual(updated.count(b"baliza:doc"), 1)
        self.assertEqual(updated.endswith(b"\n"), source.endswith(b"\n"))
        self.assertEqual(len(updated.splitlines()), len(source.splitlines()) + 1)
        return updated.decode("utf-8-sig").splitlines()[-1]

    def test_python_docstrings_headers_and_line_numbers(self):
        data = (
            "#!/usr/bin/python\n# coding: utf-8\n"
            "# arquitetura:mapa-inicio\n# mapa manual\n# arquitetura:mapa-fim\n"
            '"""Meu módulo."""\nfrom __future__ import annotations\n'
            "class Conta:\n    def lançar(self): pass\n"
            "def _helper(): pass\nasync def obter():\n"
            '    """Busca o lançamento."""\n    def local(): pass\n'
        ).replace("\n", "\r\n").encode("utf-8-sig")
        footer = self.checked("service.py", data)
        self.assertTrue(footer.startswith("# baliza:doc["))
        self.assertTrue(footer.endswith("O módulo define Conta e obter."))
        updated = annotate("service.py", data)
        self.assertTrue(updated.endswith(b"\r\n"))
        self.assertEqual(ast.dump(ast.parse(data), include_attributes=True),
                         ast.dump(ast.parse(updated), include_attributes=True))

    def test_typescript_preserves_directives_and_lists_only_exports(self):
        raw = (
            "// @sema pedido.criar\n'use server';\n"
            "/* export const nota = 1 */\n"
            "const frase = 'export class Escondida {}';\n"
            "function local() {}\n"
            "/** Arredonda centavos. */\n"
            "export function roundMoney(value: number) { return Math.round(value * 100) / 100; }\n"
            "export type Moeda = 'BRL';\n"
            "export async function total() { return roundMoney(2); }\n"
            'export { local as auxiliar, cor } from "./paleta";'
        ).replace("\n", "\r\n").encode("utf-8-sig")
        footer = self.checked("src/lib/utils.ts", raw)
        self.assertTrue(footer.startswith("// baliza:doc["))
        self.assertTrue(footer.endswith("Exporta roundMoney, Moeda, total, auxiliar e cor."))
        self.assertFalse(annotate("src/lib/utils.ts", raw).replace(b"\r\n", b"").count(b"\n"))

    def test_script_headers_and_other_languages(self):
        for path, source, expected in (
            ("app.jsx", "'use client';\nexport const App = () => <p>OK</p>;", "App"),
            ("page.tsx", "export default async function Home() { return <p>OK</p>; }", "Home (padrão)"),
            ("cli.cjs", "#!/usr/bin/env node\nmodule.exports.run = () => 2;", "run"),
            ("app.go", "//go:build linux\n\npackage app\nfunc algo() {}\nfunc Rodar() {}\n", "Rodar"),
            ("app.rs", "#![allow(dead_code)]\npub(crate) fn interno() {}\npub async fn run() {}", "run"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.checked(path, source.encode()).endswith(f"Exporta {expected}."))

    def test_refreshes_single_generated_summary(self):
        original = annotate("app.ts", b'export { roundMoney };\n')
        modified = original.replace(b"roundMoney", b"total", 1)
        refreshed = annotate("app.ts", modified)
        self.assertEqual(refreshed, annotate("app.ts", b'export { total };\n'))
        self.assertNotIn(b"roundMoney", refreshed)
        self.assertEqual(refreshed.count(b"baliza:doc"), 1)

    def test_refuses_edited_moved_duplicated_or_ambiguous_markers(self):
        original = annotate("app.ts", b"export const t = 1;\n")
        for source in (
            original.replace(b"Exporta", b"Escrito manualmente"),
            original.replace(b"doc[", b"doc[00"),
            original + b"export const u = 0;\n",
            original + original,
            b'export const mensagem = "baliza:doc";',
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "annotation"):
                annotate("app.ts", source)

    def test_short_even_with_many_declarations(self):
        code = "".join(f"export function processarItem{i}() {{}}\n" for i in range(100))
        footer = self.checked("lib.js", code.encode())
        self.assertIn("e mais", footer)
        self.assertLessEqual(len(footer), 120)

    def test_unavailable_or_ambiguous_input_fails_closed(self):
        for path, data in (
            ("app.sql", b"CREATE TABLE x (id INTEGER);"),
            ("app.py", b"def incompleta(:\n"),
            ("app.py", b"# coding: latin-1\ndef ok(): pass\n"),
            ("app.py", b"# coding: utf-8\ndef ok(): pass\n#\x80"),
            ("app.py", b"# @generated\ndef ok(): pass\n"),
            ("app.py", b"def ok(): pass\n#\x00"),
            ("app.ts", b"export function ok() {"),
            ("app.ts", b"export const x = 2; /*"),
            ("app.ts", b"export const x = 2; const y = '"),
            ("app.d.ts", b"export interface Types {}"),
            ("app.min.js", b"export const x = 2;"),
            ("app.js", b"export const x = 2;\n//# sourceMappingURL=a.map\n"),
            ("app.js", b"const mock = 'export class Test';"),
            ("app.js", b"export default { a, b };"),
            ("app.js", b"obj.exports.local = 1; exports.local === 1;"),
            ("app.js", b"function interna() {}"),
        ):
            with self.subTest(path=path, data=data), self.assertRaises(ValueError):
                annotate(path, data)
