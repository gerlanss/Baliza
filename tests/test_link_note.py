"""Navigation may edit only its own line, without executing the source."""
import ast
from codecs import BOM_UTF8
from hashlib import sha256
import unittest

from baliza.link_note import update
from baliza.manifest import START, END


LINKS = dict(imports=["src/frete.py"], used_by=["cli.py"], tests=["tests/test_frete.py"])


class LinkNote(unittest.TestCase):
    def roundtrip(self, path, data, links=LINKS):
        result = update(path, data, links)
        self.assertEqual(result.count(b"baliza:links"), 1)
        self.assertEqual(update(path, result, links), result)
        self.assertEqual(update(path, result, {}), data)
        self.assertEqual(update(path, result, links, remove=True), data)
        self.assertEqual(update(path, data, {}), data)
        self.assertEqual(update(path, data, links, remove=True), data)
        return result

    def test_python_preserves_preamble_manifest_ast_and_footer(self):
        header = ("#!/usr/bin/env python\r\n# -*- coding: utf-8 -*-\r\n"
                  f"{START}\r\n# Módulo: cobrança\r\n{END}\r\n").encode("utf-8-sig")
        code = ('\r\n"""Lança a cobrança."""\r\nfrom __future__ import annotations\r\n'
                'raise RuntimeError("não executar")\r\n# baliza:doc[manual] final').encode()
        result = self.roundtrip("src/preço.py", header + code)
        line, rest = result[len(header):].split(b"\r\n", 1)
        self.assertTrue(result.startswith(header))
        self.assertRegex(line, rb"^# baliza:links\[[a-f0-9]{12}\] Uses src/frete\.py "
                               rb"\| Used by cli\.py \| Tests tests/test_frete\.py$")
        self.assertEqual(rest, code)
        self.assertEqual(ast.dump(ast.parse(header + code)), ast.dump(ast.parse(result)))

    def test_cookie_on_second_line_and_manual_note_attached_to_definition(self):
        header = b"# Copyright\n# coding=utf8\n"
        body = b"# baliza: pendente detalhe manual\ndef total(): return 1\n"
        result = self.roundtrip("app.py", header + body)
        self.assertTrue(result.startswith(header + b"# baliza:links["))
        self.assertTrue(result.endswith(b"\n" + body))

    def test_js_family_preserves_directives_and_attached_pragmas(self):
        for ext in ("js", "cjs", "mjs", "jsx", "ts", "tsx", "cts", "mts"):
            with self.subTest(ext=ext):
                header = (BOM_UTF8 + b'#!/usr/bin/env node\r\n/// <reference types="node" />\r\n'
                          b'// @ts-check\r\n// @sema order.create\r\n\r\n"use strict";\r\n\'use client\'\r\n')
                body = b"// @ts-expect-error reason\r\nexport const App = () => "
                body += b"<p>OK</p>;" if ext.endswith("x") else b"42;"
                result = self.roundtrip(f"src/App.{ext}", header + body)
                self.assertTrue(result.startswith(header + b"// baliza:links["))
                self.assertTrue(result.endswith(b"\r\n" + body))

    def test_refresh_after_edit_and_keep_mixed_line_endings(self):
        old = update("app.ts", b"export const x = 1;\n", LINKS)
        edit = b"import './novo';\nexport const x = 2;\r\n"
        new = update("app.ts", old.splitlines(keepends=True)[0] + edit, dict(imports=["novo.ts"]))
        self.assertEqual(new, update("app.ts", edit, dict(imports=["novo.ts"])))
        self.assertNotIn(b"frete", new)
        self.assertEqual(update("app.ts", new, {}, remove=True), edit)

    def test_only_whole_paths_and_no_more_than_two_per_group(self):
        links = {key: [f"{key}/{'x'*100}.ts", f"{key}/c.ts", f"{key}/b.ts",
                       f"{key}/a.ts", f"{key}/a.ts"] for key in LINKS}
        result = self.roundtrip("app.ts", b"export {};", links)
        body = result.decode().splitlines()[0].partition("] ")[2]
        self.assertEqual(body, "Uses imports/a.ts, imports/b.ts | Used by used_by/a.ts, used_by/b.ts"
                               " | Tests tests/a.ts, tests/b.ts")
        self.assertEqual(update("app.ts", result, {k: v[::-1] for k, v in links.items()}), result)

    def test_budget_shares_space_across_directions(self):
        links = {key: [f"{key}/{'a'*28}{i}.ts" for i in range(5)] for key in LINKS}
        line = self.roundtrip("app.ts", b"export {};", links).decode().splitlines()[0]
        self.assertLessEqual(len(line), 180)
        for names in links.values():
            self.assertIn(names[0], line)
            self.assertNotIn(names[1], line)
        self.assertEqual(update("app.py", b"pass", dict(imports=["a"*181 + ".py"])), b"pass")

    def test_does_not_print_injected_unverified_or_self_paths(self):
        bad = ["/opt/app.js", "C:/dir/a.ts", "a\\b.ts", "foo/../bar.ts", "a//b.ts", "./a.ts",
               "app.ts", "a\nexport.ts", "b\rx.ts", "bad\0.ts", "x\u2028y.js", "x\u202ez.js",
               "x | Tests foo.js", "a;cmd.ts", "not-a-source", "some.json", "file://app.ts"]
        code = b"export {};"
        self.assertEqual(update("app.ts", code, dict(imports=bad)), code)
        result = self.roundtrip("app.ts", code, dict(imports=bad + ["src/(home)/[id]/preço.tsx"]))
        self.assertTrue(result.decode().splitlines()[0].endswith(" Uses src/(home)/[id]/preço.tsx"))

    def test_rejects_edited_duplicate_moved_or_literal_markers_even_on_removal(self):
        result = update("app.ts", b"export {};", LINKS)
        line = result.splitlines(keepends=True)[0]
        for source in (result.replace(b"Uses", b"See"), result.replace(b"links[", b"links[ab"),
                       result.replace(b"links[", b"lins["),
                       result.replace(b"baliza:links", b"Baliza:Links"), b" " + result,
                       line + result, b"let a = 1;\n" + result, b"/*\n" + line + b"*/\n",
                       b'const s = "baliza:links";\n', line.rstrip()):
            for remove in (True, False):
                with self.subTest(source=source, remove=remove), self.assertRaises(ValueError):
                    update("app.ts", source, LINKS, remove=remove)

    def test_checksum_alone_cannot_authorize_removing_code(self):
        for body in ("Uses safe.ts\u2028run()", "Uses safe.ts\u2029run()", "Uses ../outside.ts"):
            checksum = sha256(body.encode()).hexdigest()[:12]
            data = f"// baliza:links[{checksum}] {body}\nexport {{}};".encode()
            with self.subTest(body=body), self.assertRaises(ValueError):
                update("app.ts", data, {}, remove=True)

    def test_does_not_confuse_docstring_lines_with_a_coding_cookie(self):
        code = b'"""Example:\n# coding: latin-1\n"""\n'
        result = self.roundtrip("mod.py", code)
        self.assertTrue(result.startswith(b"# baliza:links["))
        self.assertTrue(result.endswith(code))

    def test_rejects_unsafe_or_unsupported_sources(self):
        for path, data in (
                ("q.go", b"package q"), ("app.vue", b"<template/>"), ("app.d.ts", b"declare const z;"),
                ("app.min.js", b"var a=1;"), ("src/generated/a.js", b"var a=1;"),
                ("app.js", b"x();" * 1500), ("app.js", b"x();\n//# sourceMappingURL=app.map"),
                ("app.js", b"// @generated\nx();"), ("app.js", b"/* Generated by X */\nx();"),
                ("app.tsx", b"/* unclosed"), ("app.ts", b"export function fn() {"),
                ("app.ts", b"let message = 'unfinished"), ("app.ts", b"const a = 2;\x00"),
                ("app.py", b"# coding: latin1\npass"), ("app.py", b"def invalid(:"),
                ("app.py", b"return 1"), ("app.py", b"pass\rpass"), ("app.py", b"#\xff"),
                ("app.py", b"#!/usr/bin/python"), ("app.py", (START + "\npass\n").encode()),
                ("app.py", (START + "\npass\n" + END + "\n").encode()),
                ("app.py", (START + "\n" + START + "\n" + END + "\n").encode())):
            with self.subTest(path=path, data=data[:40]), self.assertRaises(ValueError):
                update(path, data, LINKS)
