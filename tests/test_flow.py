"""Chamadas diretas, projeções de argumentos e fontes públicas de reuso."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from baliza import flow, organization, responsibilities
from baliza.portable import Project


def project(files):
    return Project(Path.cwd(), persist=False, snapshot=(files, []))


def recommendations(files, path, target=None):
    p = project(files)
    return flow.sources(p, [*organization.audit(p), *responsibilities.audit(p)], path, target)


CALC = """export function evaluate(total: number, rows: Input[]) {
  const cents = (n: number) => Math.round(n * 100);
  const selected = rows
    .filter(item => item.enabled && item.amount > 0)
    .map(item => ({ price: cents(item.amount) }));
  return { selected, total };
}
"""
SEND = """import { evaluate as price } from './calc';
export function checkout(items: Input[], total: number) {
  const values = items
    .filter((record) => record.enabled && record.amount > 0)
    .map(record => ({ price: round(record.amount) }));
  const { selected } = price(total, values);
  return selected;
}
"""
CATALOG = "export const stages = ['CHECK', 'CONFIRM', 'FINISH'] as const;\n"
COPY = "const steps = ['CHECK', 'CONFIRM', 'FINISH'];\n"


class Flow(TestCase):
    def test_passed_result_renamed_parameters_and_different_projections(self):
        files = {"calc.ts": CALC, "ui.ts": SEND}
        row, = flow.audit(project(files))
        self.assertEqual((row["rule"], row["confidence"], row["path"], row["line"]),
                         ("preparo_repetido", "high", "ui.ts", 4))
        self.assertEqual(row["related"], [
            dict(path="calc.ts", line=4, name="evaluate"), dict(path="ui.ts", line=6, name="evaluate")])
        self.assertIn("filter", row["note"])
        self.assertIn("map", row["note"])
        changed, = flow.audit(project({"ui.ts": "\n"+SEND, "calc.ts": "\n"+CALC}))
        self.assertEqual(changed["key"], row["key"])
        self.assertEqual(changed["line"], row["line"]+1)
        reused = """import { evaluate } from './calc';
function checkout(items, n) {
  const { selected } = evaluate(n, items);
  return selected.map(record => round(record.amount));
}"""
        self.assertEqual(flow.audit(project({**files, "ui.ts": reused})), [])

    def test_no_edge_different_criteria_mutation_and_shadowing(self):
        for source in (SEND.replace("price(total, values)", "price(values, total)"),
                       SEND.replace("price(total, values)", "price(total, other)"),
                       SEND.replace("> 0", ">= 0"), SEND.replace("record.enabled", "record.visible"),
                       SEND.replace("./calc", "./missing"), SEND.replace("./calc", "external"),
                       SEND.replace("const {", "values = source; const {"),
                       SEND.replace("checkout(items", "checkout(price, items"),
                       SEND.replace("const {", "if (override) return;\n  const {")):
            with self.subTest(source=source):
                self.assertFalse(flow.audit(project({"calc.ts": CALC, "ui.ts": source})))
        self.assertFalse(flow.audit(project({"calc.ts": CALC.replace("export ", ""), "ui.ts": SEND})))
        self.assertFalse(flow.audit(project({"calc.ts": CALC, "ui.test.ts": SEND})))

    def test_arrows_same_input_and_inline_argument(self):
        for op in (".sort((a,b)=>a.id-b.id)", ".map(x=>x.code)", ".trim().toLowerCase()"):
            head = f"export const transform = rows => rows{op};\n"
            same = f"const prepare = items => {{ const result = items{op}; return transform(items); }};"
            inline = f"const prepare = items => transform(items{op});"
            for caller in (same, inline):
                with self.subTest(caller=caller):
                    row, = flow.audit(project({"lib.js": head+caller}))
                    self.assertIn("transform", row["note"])

    def test_helper_shared_across_files_must_receive_the_original_value(self):
        files = {"lib.js": "export function normalizeItems(x) { return x; }",
                 "calc.js": """import { normalizeItems as clean } from "./lib";
export function evaluate(items) { const ready = clean(items); return ready; }""",
                 "ui.js": """import { normalizeItems } from "./lib";
import { evaluate } from "./calc";
function run(x) { const normalized = normalizeItems(x); return evaluate(x); }"""}
        row, = flow.audit(project(files))
        self.assertEqual(row["confidence"], "medium")
        self.assertIn("normalizeItems", row["note"])
        for replacement in ("evaluate(normalized)", "evaluate(other)"):
            body = files["ui.js"].replace("evaluate(x)", replacement)
            self.assertFalse(flow.audit(project({**files, "ui.js": body})))
        files["ui.js"] = files["ui.js"].replace("evaluate(x)", "evaluate(normalized)")
        files["lib.js"] = "export const normalizeItems = input => input.trim().toLowerCase();"
        row, = flow.audit(project(files))
        self.assertIn("o resultado", row["note"])

    def test_python_comprehension_sort_and_import_aliases(self):
        for expr in ("[item.key for item in rows if item.enabled]", "sorted(rows, reverse=True)",
                     "rows.strip().lower()", "list(map(str, rows))", "sorted(rows, key=lambda item: item.id)"):
            files = {"pkg/report.py": "from .engine import calculate as find\n"
                     f"def run(rows):\n    done = {expr}\n    return find(done)",
                     "pkg/engine.py": f"def calculate(data):\n    return {expr.replace('rows','data').replace('item','e')}"}
            with self.subTest(expr=expr):
                row, = flow.audit(project(files))
                self.assertEqual(row["related"][0]["path"], "pkg/engine.py")
                qualified = files["pkg/report.py"].replace("from .engine import calculate as find",
                                                          "import pkg.engine as e").replace("find(", "e.calculate(")
                self.assertEqual(flow.audit(project({**files, "pkg/report.py": qualified})), [row])
                for body in ("from unrelated import calculate as find", ""):
                    files["pkg/report.py"] = body+"\n"+files["pkg/report.py"].split("\n", 1)[1]
                    self.assertFalse(flow.audit(project(files)))

    def test_literals_are_hashed_and_facts_survive_json_cache(self):
        body = """function byKey(rows) { return rows.filter(x => x.key === "Confidential"); }
function run(rows) { return byKey(rows.filter(x => x.key === "Confidential")); }"""
        p = project({"a.js": body})
        p.records = json.loads(json.dumps(p.records))
        self.assertNotIn("Confidential", str(p.records["a.js"]["flow"]))
        with patch("baliza.flow.facts", side_effect=AssertionError("cache ignorado")):
            row, = flow.audit(p)
            self.assertNotIn("Confidential", str(row))
        self.assertFalse(flow.audit(project({"a.js": body.replace("Confidential", "Other", 1)})))
        for invalid in ("// "+body.replace("\n", "\n// "), "/* "+body+" */", body*10000, "// @generated\n"+body,
                        "const description = `\n"+body+"\n`;"):
            self.assertEqual(flow.facts("bad.js", invalid), {})
        self.assertEqual(flow.facts("bad.py", "def x("), {})


class Recommendations(TestCase):
    def test_linked_views_only_and_no_import_back_into_owner(self):
        files = {"workflow.ts": CATALOG,
                 "engine.ts": """export type Choice = "NOW" | "LATER";
export function submit(amount, total) { if (amount - total > 0.01) return false; }
export function refund() { return 0; }""",
                 "api.ts": "import {submit} from './engine';\nsubmit(3,2);",
                 "form.tsx": COPY + """type Choice = "NOW" | "LATER";
function Form() {
  const blocked = amount - total > 0.01;
  let option: Choice;
  return steps;
}
function Other() { return false; }""",
                 "unknown.tsx": "type Choice = 'LATER' | 'NOW';"}
        found = recommendations(files, "engine.ts", "submit")
        self.assertEqual({r["name"] for r in found}, {"stages", "Choice", "submit"})
        self.assertTrue(all(r["for_paths"] == ["form.tsx"] for r in found))
        self.assertFalse(recommendations(files, "engine.ts", "refund"))
        self.assertFalse(recommendations(files, "form.tsx", "Other"))
        self.assertEqual({r["name"] for r in recommendations(files, "form.tsx", "Form")},
                         {"stages", "Choice", "submit"})

    def test_equal_public_copies_and_evidence(self):
        files = {"a.ts": CATALOG.replace("stages", "steps"), "b.ts": CATALOG}
        self.assertFalse(recommendations(files, "a.ts"))
        files.update({"view.ts": "import {stages} from './b';",
                      "view.test.ts": "import {stages} from './b';",
                      "flow.sema": "module ui\n task steps\n typescript: stages\n"})
        row, = recommendations(files, "a.ts")
        self.assertEqual((row["path"], row["name"], row["consumers"], row["tests"], row["contracts"]),
                         ("b.ts", "stages", 1, 1, 1))
        self.assertFalse(recommendations(files, "b.ts"))

    def test_private_copies_dependency_cycles_and_reverse_layers(self):
        for provider, data in (("shared.ts", CATALOG.removeprefix("export ")),
                               ("shared.tsx", CATALOG), ("shared.ts", "'use client';\n"+CATALOG),
                               ("shared.ts", "import './bridge';\n"+CATALOG)):
            files = {provider: data, "domain.ts": COPY, "bridge.ts": "import './domain';"}
            self.assertFalse(recommendations(files, "domain.ts"))
        self.assertFalse(recommendations({"engine.ts": "'use server';\n"+CATALOG, "ui.tsx": COPY}, "ui.tsx"))

    def test_long_windows_comment_prefix_and_directives(self):
        from baliza.flow import _directive
        prefix = "// rule  \r\n" * 300 + " /* more */\r\n"
        self.assertIsNone(_directive(prefix + "export function use() {}"))
        self.assertIsNone(_directive(prefix + "// use server\r\nexport function foo() {}"))
        self.assertEqual(_directive(prefix + "'use client';")[1], "client")
        self.assertFalse(recommendations({"engine.ts": prefix + "'use server';\n"+CATALOG,
                                          "ui.tsx": COPY}, "ui.tsx"))

    def test_linked_copies_are_grouped_per_origin(self):
        view = "const excess = amount - total > 0.01;"
        files = {"engine.ts": "export function submit(amount,total) { if (amount - total > 0.01) return false; }",
                 "api.ts": "import { submit } from './engine';\nsubmit(3,2);",
                 "a.tsx": view, "b.tsx": view}
        row, = recommendations(files, "engine.ts", "submit")
        self.assertEqual(row["for_paths"], ["a.tsx", "b.tsx"])
