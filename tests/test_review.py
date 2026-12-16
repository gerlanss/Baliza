"""The report is queryable. The hook highlights only high-confidence new findings."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from isolated_profile import isolate_preferences
from baliza import hook_runtime as hook, review
from baliza.__main__ import main
from baliza.install import last_stop
from baliza.portable import Project
from baliza.project_map import MAP

DOMAIN = b"export const paymentOrder = ['PIX','CASH','CARD'] as const;\n"
COPY = b"const methods = ['PIX','CASH','CARD'];\n"


class Review(TestCase):
    def setUp(self):
        isolate_preferences(self)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.domain = self.root/"payments.ts"
        self.pos = self.root/"pos.tsx"
        self.map = self.root/MAP
        self.domain.write_bytes(DOMAIN)
        self.git("init", "--template=", "-q")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.hooksPath", "unused")
        self.commit()

    def git(self, *args):
        return check_output(["git", "-C", str(self.root), *args]).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "base")
        self.ref = self.git("rev-parse", "HEAD")

    def cli(self, *args, code=0):
        with redirect_stdout(StringIO()) as stream:
            self.assertEqual(main(["--root", str(self.root), *args, "--json"]), code)
        return json.loads(stream.getvalue())

    def event(self, kind="PostToolUse"):
        data = dict(hook_event_name=kind, session_id="test", cwd=str(self.root))
        return hook.event_result(self.root, self.ref, kind, data, portable=True)

    def test_review_on_demand_and_baseline_suppression(self):
        self.pos.write_bytes(COPY)
        self.commit()
        self.pos.write_bytes(b"\n"+COPY)
        report = self.cli("review", "--file", "payments.ts", "--limit", "1")
        self.assertEqual(report["by_rule"], {"lista_duplicada": 1})
        self.assertIn("summary", report["responsibility"])
        self.assertEqual(self.cli("review", "--changed")["total"], 0)
        self.assertFalse((self.root/".baliza").exists())
        self.assertEqual(self.cli("--portable", "health", "--changed")["totals"]["organization"], 0)
        self.assertEqual(self.cli("--portable", "health")["totals"]["organization"], 1)
        self.assertIn("evidence", self.cli("--portable", "impact", "pos.tsx")["responsibility"])
        self.assertEqual(self.event(), {})

    def test_new_group_once_even_after_blank_lines_and_again_after_repair(self):
        (self.root/".baliza").mkdir()
        self.pos.write_bytes(COPY)
        (self.root/"other.ts").write_bytes(b"type Status = 'VOID' | 'PAID';")
        self.domain.write_bytes(DOMAIN + b"export type Status = 'VOID' | 'PAID';")
        report = self.cli("--portable", "check", "--editing")
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["findings"]), 2)
        msg = self.event()["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(msg.count("Warning"), 1)
        self.assertLessEqual(len(msg.encode()), 300)
        self.pos.write_bytes(b"\n\n"+COPY)
        self.assertEqual(self.event(), {})
        self.pos.unlink()
        self.assertEqual(self.event(), {})
        self.pos.write_bytes(COPY)
        self.assertIn("lista_duplicada", str(self.event()))
        self.assertNotIn("decision", self.event("Stop"))

    def test_priority(self):
        primary = dict(rule="import_local", severity="aviso", path="a.ts", note="Confira o destino.")
        secondary = dict(rule="lista_duplicada", severity="aviso", category="organization",
                         path="b.ts", note="Confira a lista.")
        self.assertEqual(hook.describe([secondary, primary]), hook.describe([primary]))

    def test_three_auto_notes_prefer_the_shared_rule_and_skip_test_only_helpers(self):
        self.cli("preference", "--answer", "sim")
        self.domain.write_bytes(b"export function settle(paid,total){\n if (paid - total > 0.01) return false;\n}\n")
        self.pos.write_bytes(b"const overpaid = paid - total > 0.01;\n")
        for name in ("helper", "utilA", "utilB", "utilC"):
            (self.root/f"{name}.ts").write_text(f"export function {name}() {{ return 1; }}")
        for i in range(5):
            names = ["utilA", "utilB", "utilC"] + (["settle"] if i < 3 else [])
            calls = [f'import {{{n}}} from "./{n if n != "settle" else "payments"}";\n{n}();\n' for n in names]
            (self.root/f"api{i}.ts").write_text("".join(calls))
            (self.root/f"helper{i}.test.ts").write_text('import {helper} from "./helper";\nhelper();\n')
        plan = self.cli("integrate", "--auto")
        names = {c["path"] for c in plan["changes"] if c["path"] != MAP}
        self.assertEqual(len(names), 3)
        self.assertIn("payments.ts", names)
        self.assertNotIn("helper.ts", names)

    def test_impact_shows_a_copy_of_the_rule_without_claiming_a_caller(self):
        self.domain.write_bytes(b"export function settle(paid,total){\n if (paid - total > 0.01) return false;\n}\n"
                                b"export function refund(x){ return x; }")
        (self.root/"api.ts").write_bytes(b'import {settle} from "./payments";\nsettle(1,2);')
        self.pos.write_bytes(b"const overpaid = paid - total > 0.01;\n")
        data = self.cli("impact", "payments.ts", "--symbol", "settle")
        self.assertEqual([r["path"] for r in data["consumers"]], ["api.ts"])
        self.assertEqual(data["organization"][0]["path"], "pos.tsx")
        self.assertNotIn("organization", self.cli("impact", "payments.ts", "--symbol", "refund"))
        self.pos.write_bytes(b"const overpaid = paid - total > 0.02;\n")
        self.assertNotIn("organization", self.cli("impact", "payments.ts", "--symbol", "settle"))

    def test_indirect_double_preparation_is_not_a_hook_warning(self):
        body = b"""export function normalizePayments(input) {
    return input;
}
export function compute(
    input, total
) {
    const data = normalizePayments(input);
    return data;
}
export function settle(
    raw, total
) {
    const data = normalizePayments(raw);
    const state = compute(raw, total);
    return state;
}
"""
        self.domain.write_bytes(body)
        item, = self.cli("review", "--changed")["findings"]
        self.assertEqual(item["rule"], "preparo_repetido")
        self.assertEqual(item["confidence"], "medium")
        self.assertEqual(self.event(), {})
        self.domain.write_bytes(body.replace(b"compute(raw,", b"compute(data,"))
        self.assertEqual(self.cli("review")["total"], 0)

    def test_newlines_require_git_evidence(self):
        body = b"".join(f"export const item{i}={i};\n".encode() for i in range(40))
        self.domain.write_bytes(body)
        self.commit()
        self.domain.write_bytes(body.replace(b"\n", b"\r\n"))
        self.assertEqual(self.cli("review", "--changed")["by_rule"], {"finais_de_linha": 1})
        self.assertIsNone(review._eol("p.ts", body.decode(), self.domain.read_bytes().decode(), (1,1)))
        self.assertEqual(self.cli("review")["total"], 0)

    def test_incomplete_baseline_is_disclosed(self):
        self.pos.write_bytes(COPY)
        project = Project(self.root, persist=False)
        project.skipped.append("missing.ts")
        self.assertEqual(review.changed(project, {"pos.tsx"}, self.ref), ([], True))

    def test_stop_refreshes_managed_map_and_navigation_and_keeps_undo(self):
        original = b"export function total(price: number) {\n  return price;\n}\n"
        self.domain.write_bytes(original)
        self.cli("preference", "--answer", "sim")
        self.cli("integrate", "--apply", "--annotate", "payments.ts")
        before = self.map.read_bytes()
        annotated = self.domain.read_bytes()
        (self.root/"payments.test.ts").write_bytes(b'import {total} from "./payments";\ntotal(7);\n')
        self.assertEqual(self.cli("sync")["status"], "stale")
        self.assertEqual(self.event(), {})
        self.assertEqual(before, self.map.read_bytes())
        for refusal in ("depois", "nao"):
            self.cli("preference", "--answer", refusal)
            self.event("Stop")
            self.assertEqual(before, self.map.read_bytes())
        self.cli("preference", "--answer", "sim")
        with patch.object(hook, "report", return_value=None):
            self.assertEqual(self.event("Stop")["decision"], "block")
        self.assertEqual(before, self.map.read_bytes())
        self.assertNotIn("decision", self.event("Stop"))
        self.assertEqual(last_stop(self.root)["map_status"], "updated")
        self.assertIn(b"payments.test.ts", self.map.read_bytes())
        self.assertIn(b"Responsabilidades observadas", self.map.read_bytes())
        heading, rest = self.domain.read_bytes().split(b"\n", 1)
        self.assertRegex(heading, rb"^// baliza:links\[[a-f0-9]{12}\] Tests payments\.test\.ts$")
        self.assertEqual(rest, annotated)
        self.assertEqual(self.cli("sync", "--apply")["status"], "current")
        self.event("Stop")
        self.assertEqual(last_stop(self.root)["map_status"], "current")
        self.cli("integrate", "--undo", "--apply")
        self.assertFalse(self.map.exists())
        self.assertEqual(self.domain.read_bytes(), original)

    def test_edited_map_is_not_overwritten_or_reported_as_a_block(self):
        self.cli("preference", "--answer", "sim")
        self.cli("integrate", "--apply")
        self.map.write_bytes(b"# Manual")
        self.assertNotIn("decision", self.event("Stop"))
        self.assertEqual(self.map.read_bytes(), b"# Manual")
        self.assertEqual(last_stop(self.root)["map_status"], "conflict")
        self.assertEqual(self.cli("sync", "--apply", code=2)["status"], "conflict")
