from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from baliza import install
from baliza.__main__ import main
from baliza.manifest import load
from baliza.modules import create


class ModuleCreation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        shutil.copytree(Path(__file__).resolve().parents[1] / "example", self.root)
        self.params = dict(responsibility="Dar baixa.", public=["baixar"],
                           tests=["tests/test_checkout.py"], depends=["orders"])

    def cli(self, *args, code=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(main(["--root", str(self.root), *args]), code, output.getvalue())
        return json.loads(output.getvalue())

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() if p.is_file() else None
                for p in self.root.rglob("*")}

    def test_preview_then_apply_keeps_manual_code_and_updates_dependents(self):
        entry = self.root / "estoque/__init__.py"
        entry.parent.mkdir()
        manual = b"\xef\xbb\xbf#!/usr/bin/env python\r\n# coding: utf-8\r\n# manual\r\ndef baixar(q): return q - 1\r\n"
        entry.write_bytes(manual)
        before = self.snapshot()
        cmd = ("module","create","estoque","--responsibility","Dar baixa.","--public","baixar",
               "--tests","tests/test_checkout.py","--depends","orders","--json")
        plan = self.cli(*cmd)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(plan["pending_exports"])
        self.assertIn("estoque, payments", plan["diff"])
        self.assertNotIn('-      "public": ["checkout"]', plan["diff"])
        result = self.cli(*cmd, "--apply")
        self.assertEqual(result["diff"], plan["diff"])
        self.assertEqual(set(result["files"]), {"architecture.json","orders/__init__.py","estoque/__init__.py"})
        self.assertTrue(entry.read_bytes().startswith(manual.split(b"# manual")[0]))
        self.assertTrue(entry.read_bytes().endswith(manual[manual.index(b"# manual"):]))
        self.assertEqual((self.root/"payments/__init__.py").read_bytes(),before["payments/__init__.py"])
        self.assertEqual(self.cli("check","--all")["findings"], [])
        self.assertFalse(self.cli("headers")["stale"])
        after = self.snapshot()
        self.cli(*cmd, "--apply", code=2)
        self.assertEqual(self.snapshot(), after)

    def test_no_synthetic_exports_or_test_files(self):
        p = self.root / "architecture.json"
        p.write_text('{"schema":1,"extra":{"modules":[]},"modules":[]}', encoding="utf-8")
        tests = sorted((self.root/"tests").iterdir())
        result = create(load(self.root),"estoque",**dict(self.params, depends=[]),apply=True)
        self.assertEqual(result["pending_exports"], ["baixar"])
        self.assertEqual(tests,sorted((self.root/"tests").iterdir()))
        self.assertEqual(json.loads(p.read_bytes())["extra"], {"modules":[]})
        self.assertIn("export_inexistente",
                      {f["rule"] for f in self.cli("check","--all",code=1)["findings"]})

    def test_bad_input_or_unsafe_header_does_not_write(self):
        before = self.snapshot()
        for name, options in [("../estoque",{}),("class",{}),("orders",{}),
                              ("estoque",{"tests":["tests/new.py"]}),
                              ("estoque",{"depends":["bad"]}),("estoque",{"public":["?"]}),
                              ("estoque",{"responsibility":"Não # arquitetura:mapa-inicio"})]:
            with self.subTest(name=name, options=options), self.assertRaises(ValueError):
                create(load(self.root),name,**dict(self.params, **options),apply=True)
            self.assertEqual(self.snapshot(),before)
        entry = self.root/"estoque/__init__.py"
        entry.parent.mkdir()
        entry.write_bytes(b"# arquitetura:mapa-inicio\ndef baixar(): return 1\n# arquitetura:mapa-fim\n")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            create(load(self.root),"estoque",**self.params,apply=True)
        self.assertEqual(self.snapshot(),before)

    def test_write_error_rolls_back_all_entries(self):
        before = self.snapshot()
        original = install.atomic

        def fail_manifest(path, blob):
            if path.name == "architecture.json":
                raise OSError("disk error")
            original(path, blob)

        with patch.object(install, "atomic", fail_manifest), self.assertRaises(OSError):
            create(load(self.root),"estoque",**self.params,apply=True)
        self.assertEqual(self.snapshot(),before)

    def test_explain_cli_json_and_error_states(self):
        cmd = ("explain","payments/checkout.py")
        self.assertEqual(self.cli(*cmd, "--json")["references"], [])
        result = self.cli(*cmd,"--symbol","checkout","--format","json")
        self.assertEqual(result["references"][0]["path"], "tests/test_checkout.py")
        self.assertEqual(self.cli(*cmd,"--line","3","--json"),result)
        self.assertFalse(self.cli(*cmd,"--line","0","--json",code=2)["ok"])
