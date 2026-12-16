"""Integração pelo CLI em projetos descartáveis, sem depender de Git ou Node."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from baliza import integration
from baliza.__main__ import main
from baliza.preference import update


SOURCE = "src/utils.ts"
TARGET = "src/round-money.ts"
EXTRACT = ("--extract", SOURCE, "roundMoney", TARGET)
ORIGINAL = (
    b"export function roundMoney(value: number) {\r\n"
    b"  return Math.round((value + Number.EPSILON) * 100) / 100;\r\n"
    b"}\r\n"
)


class IntegrationSafety(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="baliza projeto ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "projeto"
        (self.root / "src").mkdir(parents=True)
        (self.root / SOURCE).write_bytes(ORIGINAL)
        update(self.root, answer="Sim")

    def apply(self, *options, verify=None, fails=False):
        args = ["--root", str(self.root), "integrate", *options, "--apply"]
        if verify:
            args.extend(["--verify", sys.executable, "-c", verify])
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = main(args)
        self.assertIn(code, (1, 2) if fails else (0,), output.getvalue())

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def refused(self, *options):
        before = self.snapshot()
        self.apply(*options, fails=True)
        self.assertEqual(self.snapshot(), before)

    def test_undo_preserves_each_human_edit_and_the_receipt(self):
        initial = self.snapshot()
        self.apply(*EXTRACT)
        for path in (SOURCE, TARGET, integration.MAP):
            with self.subTest(path=path):
                file = self.root / path
                saved = file.read_bytes()
                file.write_bytes(saved + b"\n// revisado\n")
                self.refused("--undo")
                file.write_bytes(saved)
        self.apply("--undo")
        self.assertEqual(self.snapshot(), initial)

    def test_existing_manual_map_is_never_adopted(self):
        doc = self.root / integration.MAP
        doc.parent.mkdir()
        doc.write_bytes(b"Mapa da equipe\n")
        self.refused(*EXTRACT)

    def test_replay_rejects_forged_backup_and_unexpected_paths(self):
        self.apply(*EXTRACT)
        receipt = self.root / integration.RECEIPT
        saved = receipt.read_bytes()
        row = json.loads(saved)
        row["before"][SOURCE] = b64encode(ORIGINAL.replace(b"100", b"200")).decode()
        receipt.write_text(json.dumps(row), encoding="utf-8")
        self.refused("--undo")
        sibling = self.root.parent / "vizinho.ts"
        sibling.write_bytes((self.root / TARGET).read_bytes())
        row = json.loads(saved)
        row["extract"][0][2] = "../vizinho.ts"
        for section in ("before", "after"):
            row[section]["../vizinho.ts"] = row[section].pop(TARGET)
        receipt.write_text(json.dumps(row), encoding="utf-8")
        self.refused("--undo")
        self.assertEqual(sibling.read_bytes(), (self.root / TARGET).read_bytes())

    def test_hardlinked_source_is_preserved(self):
        alias = self.root.parent / "compartilhado.ts"
        alias.hardlink_to(self.root / SOURCE)
        self.refused(*EXTRACT)
        self.assertTrue(alias.samefile(self.root / SOURCE))

    def test_symlinked_documentation_directory_is_preserved(self):
        outside = self.root.parent / "destino"
        outside.mkdir()
        docs = (self.root / integration.MAP).parent
        try:
            docs.symlink_to(outside, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"ambiente sem permissão para link simbólico: {exc}")
        self.refused(*EXTRACT)
        self.assertTrue(docs.is_symlink())
        self.assertEqual(list(outside.iterdir()), [])

    def test_module_collisions_and_ambiguous_paths(self):
        for path in (TARGET, "src/ROUND-MONEY.js", "src/round-money.d.ts"):
            with self.subTest(path=path):
                dest = self.root / path
                dest.write_bytes(b"// existente\n")
                self.refused(*EXTRACT)
                dest.unlink()
        for path in ("src/../round-money.ts", "src/aux.ts", "src/utils.ts:extra.ts"):
            with self.subTest(path=path):
                self.refused(*EXTRACT[:-1], path)
        self.refused(*EXTRACT, *EXTRACT)

    def test_new_module_would_overflow_the_index(self):
        with patch.object(integration, "MAX_FILES", 1):
            self.refused(*EXTRACT)

    def test_failed_verification_reverts_apply_and_undo(self):
        for undo in (False, True):
            with self.subTest(undo=undo):
                if undo:
                    self.apply(*EXTRACT)
                before = self.snapshot()
                verify = (
                    "from pathlib import Path\n"
                    f"assert Path('{TARGET}').exists() == {not undo}\n"
                    "Path('verificado').write_bytes(b'ok')\n"
                    "raise SystemExit(7)\n"
                )
                self.apply(*(("--undo",) if undo else EXTRACT), verify=verify, fails=True)
                result = self.snapshot()
                self.assertEqual(result.pop("verificado"), b"ok")
                self.assertEqual(result, before)
                (self.root / "verificado").unlink()

    def test_failed_undo_preserves_concurrent_edit_and_restores_other_files(self):
        self.apply(*EXTRACT)
        before = self.snapshot()
        verify = (
            "from pathlib import Path\n"
            f"Path('{SOURCE}').write_bytes(b'// revisado')\n"
            "raise SystemExit(1)\n"
        )
        self.apply("--undo", verify=verify, fails=True)
        self.assertEqual(self.snapshot(), {**before, SOURCE: b"// revisado"})

    def test_write_error_after_extraction_rolls_back_the_entire_batch(self):
        atomic = integration.atomic
        observed = []

        def simulate(path, data):
            if path == self.root / integration.MAP:
                observed.append(self.snapshot())
                raise OSError("disco cheio")
            atomic(path, data)

        with patch.object(integration, "atomic", side_effect=simulate):
            self.refused(*EXTRACT)
        self.assertEqual(len(observed), 1)
        self.assertIn(integration.RECEIPT, observed[0])
        self.assertIn(TARGET, observed[0])
        self.assertNotEqual(observed[0][SOURCE], ORIGINAL)

    def test_new_direct_import_blocks_deletion_of_extracted_module(self):
        self.apply(*EXTRACT)
        (self.root / "src/sale.ts").write_bytes(
            b'import { roundMoney } from "./round-money";\nexport const total = roundMoney(4);\n')
        self.refused("--undo")

    def test_new_python_import_blocks_deletion_of_extracted_module(self):
        (self.root / "pedido.py").write_bytes(b"def dobro(x):\n    return x * 2\n")
        self.apply("--extract", "pedido.py", "dobro", "calculo.py")
        (self.root / "consumidor.py").write_bytes(b"from calculo import dobro\n")
        self.refused("--undo")
