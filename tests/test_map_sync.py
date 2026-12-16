"""Sincronização silenciosa, atualização seletiva e preservação do undo."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import integration as tx, preference
from baliza.__main__ import main
from baliza.install import encoded
from baliza.map_sync import sync
from baliza.portable import Project
from baliza.project_map import MAP, checked_map


class MapSync(unittest.TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root/"price.ts"
        self.source.write_bytes(b"export function net(x: number) {\n  return x - 1;\n}\n")
        self.map = self.root/MAP
        self.receipt = self.root/tx.RECEIPT
        self.lock = self.root/".baliza/integrate.lock"

    def cli(self, *options, code=0):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
            actual = main(["--root", str(self.root), "integrate", "--apply", *options])
        self.assertEqual(actual, code, err.getvalue())

    def integrate(self, *options):
        preference.update(self.root, answer="sim")
        self.cli(*options)

    def change(self):
        test = self.root/"tests/price.test.ts"
        test.parent.mkdir(exist_ok=True)
        test.write_bytes(b'import {net} from "../price";\nnet(1);\n')
        return test

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def check(self, status, *, apply=True, project=None):
        before = self.snapshot()
        project = project or Project(self.root, persist=False)
        with patch("subprocess.run", side_effect=AssertionError("execução externa")):
            result = sync(project, apply=apply)
        self.assertEqual(result["status"], status)
        if status != "updated":
            self.assertEqual(before, self.snapshot())

    def test_absent_consent_unmanaged_and_missing_documents(self):
        self.check("disabled")
        self.assertFalse((self.root/".baliza").exists())
        preference.update(self.root, answer="sim")
        self.check("unmanaged")
        self.integrate()
        original = self.map.read_bytes()
        self.change()
        self.map.unlink()
        self.check("unmanaged")
        self.map.write_bytes(original)
        self.receipt.unlink()
        self.check("unmanaged")

    def test_later_refusal_or_conditional_answer_silences_sync(self):
        self.integrate()
        self.change()
        for answer in ("Não", "Depois", "Somente o código da loja"):
            with self.subTest(answer=answer):
                preference.update(self.root, answer=answer)
                self.check("disabled")

    def test_read_only_preview_update_idempotence_and_full_undo(self):
        original = self.source.read_bytes()
        self.integrate("--extract", "price.ts", "net", "net.ts", "--annotate", "net.ts")
        self.check("current")
        test = self.change()
        before = self.snapshot()
        self.check("stale", apply=False)
        self.check("updated")
        after = self.snapshot()
        self.assertEqual({p for p in after if after[p] != before.get(p)}, {MAP, tx.RECEIPT})
        checked_map(after[MAP])
        self.assertIn(b"tests/price.test.ts", after[MAP])
        row = json.loads(before[tx.RECEIPT])
        row["after"][MAP] = tx._stamp(after[MAP])
        self.assertEqual(row, json.loads(after[tx.RECEIPT]))
        with patch.object(tx, "_apply", side_effect=AssertionError("escrita redundante")):
            self.check("current")
        self.cli("--undo")
        self.assertEqual(original, self.source.read_bytes())
        self.assertFalse((self.root/"net.ts").exists())
        self.assertFalse(self.map.exists())
        self.assertTrue(test.exists())

    def test_source_edits_do_not_become_part_of_the_undo_record(self):
        self.integrate("--annotate", "price.ts")
        initial = json.loads(self.receipt.read_bytes())
        changed = self.source.read_bytes() + b"\nexport function more() { return 5; }\n"
        self.source.write_bytes(changed)
        self.check("updated")
        self.assertEqual(changed, self.source.read_bytes())
        row = json.loads(self.receipt.read_bytes())
        self.assertEqual(row["before"], initial["before"])
        self.assertEqual(row["after"]["price.ts"], initial["after"]["price.ts"])
        self.cli("--undo", code=2)
        self.assertEqual(changed, self.source.read_bytes())

    def test_preview_receipt_remains_reversible_after_new_map(self):
        original = self.source.read_bytes()
        self.integrate()
        old = json.loads(self.receipt.read_bytes())
        old.pop("documentation", None)
        old["annotate"] = ["price.ts"]
        old["before"]["price.ts"] = tx._encode(original)
        annotated = tx.annotate("price.ts", original, responsibility=False)
        self.source.write_bytes(annotated)
        old["after"]["price.ts"] = tx._stamp(annotated)
        self.receipt.write_bytes(encoded(old))
        self.change()
        self.check("updated")
        self.assertEqual(annotated, self.source.read_bytes())
        self.assertNotIn("documentation", json.loads(self.receipt.read_bytes()))
        self.cli("--undo")
        self.assertEqual(original, self.source.read_bytes())

    def test_preserves_managed_crlf_and_prior_map_for_undo(self):
        self.integrate()
        previous = self.map.read_bytes().replace(b"\n", b"\r\n")
        self.map.write_bytes(previous)
        (self.root/"extra.ts").write_bytes(b"export function total() {return 0;}\n")
        self.cli()
        self.change()
        self.check("updated")
        self.assertNotIn(b"\n", self.map.read_bytes().replace(b"\r\n", b""))
        self.cli("--undo")
        self.assertEqual(previous, self.map.read_bytes())

    def test_partial_index_busy_transaction_and_concurrent_change(self):
        self.integrate()
        self.change()
        partial = self.root/"broken.ts"
        partial.write_bytes(b"\0")
        self.check("partial")
        partial.unlink()
        self.lock.touch()
        self.check("busy")
        self.lock.unlink()
        # Uma nova alteração posterior à captura do índice impede a gravação.
        stale = Project(self.root, persist=False)
        (self.root/"changed.py").write_bytes(b"print(2)\n")
        self.check("conflict", project=stale)
        self.assertFalse(self.lock.exists())

    def test_revocation_after_rendering_is_checked_again_before_write(self):
        self.integrate()
        self.change()
        from baliza import map_sync
        render = map_sync.generate
        before = self.snapshot()

        def revoke(*args):
            result = render(*args)
            preference.update(self.root, answer="nao")
            return result

        with patch.object(map_sync, "generate", side_effect=revoke):
            result = sync(Project(self.root, persist=False), apply=True)
        self.assertNotEqual(result["status"], "updated")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(preference.state(self.root)["status"], "no")

    def test_manual_change_and_unprotected_record_are_not_overwritten(self):
        self.integrate()
        self.change()
        saved = self.map.read_bytes()
        self.map.write_bytes(saved + b"manual")
        self.check("conflict")
        self.map.write_bytes(saved)
        (self.root/tx.IGNORE).unlink()
        self.check("conflict")

    def test_rejects_unexpected_or_corrupted_receipt_without_modifying_any_file(self):
        self.integrate("--annotate", "price.ts")
        self.change()
        original = self.receipt.read_bytes()
        for key in ("unexpected", "source_before", "source_after", "map_after", "map_before"):
            with self.subTest(key=key):
                row = json.loads(original)
                if key == "unexpected":
                    row["after"]["../out.ts"] = "0"*64
                elif key == "source_before":
                    row["before"]["price.ts"] = tx._encode(b"export function x() {return 0;}\n")
                elif key == "source_after":
                    row["after"]["price.ts"] = "0"*64
                elif key == "map_after":
                    row["after"][MAP] = "0"*64
                else:
                    row["before"][MAP] = tx._encode(b"invalid")
                self.receipt.write_bytes(encoded(row))
                self.check("conflict")

    def test_links_and_hardlinks_are_not_updated(self):
        self.integrate()
        self.change()
        alias = self.root/"other.md"
        alias.hardlink_to(self.map)
        self.check("conflict")
        alias.unlink()
        self.map.rename(alias)
        try:
            self.map.symlink_to(alias)
        except OSError as exc:
            self.skipTest(str(exc))
        self.check("conflict")

    def test_failed_map_write_restores_previous_receipt(self):
        self.integrate()
        self.change()
        atomic = tx.atomic
        writes = []

        def faulty(path, blob):
            writes.append(path)
            if path == self.map:
                raise OSError("disco cheio")
            atomic(path, blob)

        with patch.object(tx, "atomic", side_effect=faulty):
            self.check("conflict")
        self.assertEqual(writes, [self.receipt, self.map, self.receipt])
        self.assertFalse(self.lock.exists())
        self.check("updated")
