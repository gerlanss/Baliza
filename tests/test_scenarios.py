"""Entradas estáticas em snapshots. Nenhum import ou teste da amostra deve rodar."""
import json
from pathlib import Path
from textwrap import dedent
import unittest
from unittest.mock import patch

from baliza.portable import Project
from baliza.scenarios import audit, facts, untested


def project(files, *, skipped=(), reuse=None):
    return Project(Path.cwd(), snapshot=({path: dedent(code) for path, code in files.items()}, skipped),
                   reuse=reuse, persist=False)


def statuses(row):
    return {s["name"]: s["status"] for s in row["scenarios"]}


class Scenarios(unittest.TestCase):
    def test_resolved_alias_and_reference_at_the_call_not_the_title(self):
        files = {
            "tsconfig.json": '{"compilerOptions":{"paths":{"@/*":["./src/*"]}}}',
            "src/a.ts": "export function classify(n: number) {return n >= 12;}",
            "src/b.ts": "export function classify(n: number) {return n >= 20;}",
            "tests/order.spec.ts": """\
                import {classify as rank} from '@/a';
                it("rank(12)", () => {
                    // rank(12)
                    const unused = () => rank(12);
                    mock.rank(12);
                    expect(rank(13)).toBe(true);
                });
                it.skip("ignorado", () => rank(12));
            """,
        }
        p = project(files)
        row, = audit(p)
        self.assertEqual(row["path"], "src/a.ts")
        self.assertEqual(row["gaps"], 2)
        self.assertEqual(statuses(row), {"n < 12": "missing", "n = 12": "missing", "n > 12": "observed"})
        self.assertEqual(row["scenarios"][-1]["tests"], [{"path": "tests/order.spec.ts", "line": 6}])
        self.assertEqual(audit(p, ["src/b.ts"]), [])
        self.assertEqual(audit(p, ["tests/order.spec.ts"]), [row])
        self.assertEqual(audit(p, []), [])
        files["src/a.ts"] = "\n\n"+files["src/a.ts"]
        shifted, = audit(project(files, reuse=p))
        self.assertEqual(shifted["key"], row["key"])
        self.assertNotEqual(shifted["line"], row["line"])
        files["tsconfig.json"] = "{}"
        self.assertFalse(audit(project(files, reuse=p)))

    def test_cache_round_trip_parametrization_alternatives_and_defaults(self):
        p = project({
            "logic.js": """\
                export function compare(a, b, mode = "max") {
                    switch (mode) {
                        case "min": return a < b;
                        case "max": return a > b;
                    }
                }
            """,
            "logic.test.js": """\
                import {compare} from './logic';
                test.each([[3, 4], [4, 4]])('pares', (a, b) => compare(a, b));
                test('outro', () => compare(4, 3, "min"));
            """,
        })
        p.records = json.loads(json.dumps(p.records))
        with patch("baliza.scenarios.facts", side_effect=AssertionError("releitura")):
            row, = audit(p)
        self.assertEqual(set(statuses(row)), {"mode = min", "mode = max", "a < b", "a = b", "a > b"})
        self.assertEqual(set(statuses(row).values()), {"observed"})
        self.assertEqual(row["gaps"], 0)
        self.assertIn("cobertura", row["note"])

    def test_ambiguous_dynamic_incomplete_or_unlinked(self):
        files = {"rate.js": "export const rate = n => n >= 0;",
                 "rate.spec.js": "import {rate} from './rate'; test('d', () => rate(read()));"}
        row, = audit(project(files))
        self.assertEqual(set(statuses(row).values()), {"unknown"})
        self.assertEqual(row["gaps"], 0)
        files["rate.spec.js"] = "import {rate} from './rate'; test('d', () => rate(1));"
        row, = audit(project(files, skipped=["other.test.ts"]))
        self.assertEqual(set(statuses(row).values()), {"unknown", "observed"})
        files["rate.js"] += " function rate(n){return n < 5;}"
        self.assertEqual(audit(project(files)), [])
        files["rate.spec.js"] = "test('x', () => rate(-2));"
        files["rate.js"] = "export function rate(n){return n < 5;}"
        self.assertEqual(audit(project(files)), [])

    def test_default_import_shadowing_regex_and_private_inputs(self):
        files = {
            "limit.js": "export default function check(n) {return n < -2;}",
            "limit.test.js": """\
                import apply from './limit';
                test('local', () => { function apply(n) { return n; } apply(-2); });
                test('real', () => {
                    expect(/apply(-2)/.test('texto')).toBe(false);
                    apply(-3, "private_value");
                });
            """,
        }
        p = project(files)
        row, = audit(p)
        self.assertEqual(row["name"], "check")
        self.assertEqual(statuses(row)["n = -2"], "missing")
        self.assertEqual(statuses(row)["n < -2"], "observed")
        self.assertNotIn("private_value", json.dumps(p.records["limit.test.js"]["scenarios"]))

    def test_python_imports_kwargs_loops_and_parametrize(self):
        files = {
            "src/area/volume.py": """\
                raise AssertionError('não importar')
                def allowed(level, mode="dry"):
                    return level >= 0 and mode == "wet"
            """,
            "tests/test_area.py": """\
                from area.volume import allowed as accept
                import area.volume as lib
                @pytest.mark.parametrize("qty", [-1, 1])
                def test_values(qty):
                    assert accept(level=qty)
                def test_flags():
                    for flag in ["dry", "wet"]:
                        assert lib.allowed(1, flag)
                    def unused(): lib.allowed(0)
            """,
        }
        row, = audit(project(files))
        self.assertEqual(row["path"], "src/area/volume.py")
        self.assertEqual([k for k, v in statuses(row).items() if v == "missing"], ["level = 0"])
        self.assertEqual(row["gaps"], 1)
        files["tests/test_more.py"] = "def broken("
        row, = audit(project(files))
        self.assertEqual(statuses(row)["level = 0"], "unknown")
        files["area/volume.py"] = files["src/area/volume.py"]
        self.assertFalse(audit(project(files)))

    def test_limits_and_serialization(self):
        for code in ("import {f} from './x';" + "(" * 200, "x" * 300000,
                     "import {f} from './x'; test('x', () => {" +
                     "for (const a of [1,2,3,4,5,6]) {" * 6 + "f(a);" + "}" * 6 + "});"):
            self.assertEqual(facts("cases.test.js", code), {"incomplete": True})
        self.assertEqual(facts("unknown.java", "class Sample {}"), {})

    def test_untested_only_public_rules_without_direct_or_indirect_links(self):
        files = {
            "lib.js": """\
                function hidden(x) { return x < 3; }
                export function check(x) { return x === 'ok'; }
                export function relay(x) { return check(x); }
                export const fee = n => n >= 7;
                export const direct = n => n > 0;
                export const noRule = n => n * 2;
            """,
            "lib.spec.js": """\
                import {relay, direct} from './lib';
                test('chamadas', function () { relay('ok'); direct(external()); });
            """,
            "src/m.py": """\
                def _hidden(x): return x > 10
                def cutoff(x): return x >= 0
                def gate(x): return cutoff(x)
                def absent(x): return x == 'new'
            """,
            "tests/test_m.py": "from m import gate as submit\ndef test_gate(): submit(0)",
        }
        p = project(files)
        rows = [dict(path="lib.js", name="fee", line=4), dict(path="src/m.py", name="absent", line=4)]
        self.assertEqual(untested(p), rows)
        self.assertEqual(untested(p, ["src/m.py"]), rows[1:])
        self.assertEqual(untested(p, []), [])
        self.assertEqual(untested(project(files, skipped=["tests/test_more.py"])), rows[:1])


RULE = """\
    export function split(lines: Row[], target: number) {
        const minor = (v: number) => Math.round(v * 100);
        const limit = minor(target);
        const green = lines.filter(x => x.kind === "G").reduce((a, x) => a + minor(x.units), 0);
        const rest = lines.filter(x => x.kind !== "G").reduce((a, x) => a + minor(x.units), 0);
        const required = Math.max(0, limit - rest);
        const balance = Math.max(0, required - green);
        const over = rest > limit;
        return {balance, over};
    }
    export function assess(xs: Row[], n: number, route: string = "A") {
        const info = split(xs, n);
        return route === "B" ? info.balance : info.over;
    }
"""
CASES = """\
    import {assess as evaluate} from '../rule';
    const line = (kind: string, units: number) => ({kind, units});
    test("delta", () => {
        for (const total of [2, 10]) {
            for (const id of ["J", "K"] as const) {
                const low = [line(id, total - 0.01)];
                assert.equal(evaluate(low, total), false);
                evaluate([line(id, total + 0.01), line("G", 1)], total);
            }
        }
    });
    test("tuplas", () => {
        for (const [parts, total] of [
            [[line("G", .1), line("J", .2)], .3],
            [[line("J", 1.005), line("G", .5)], 1.5],
        ] as const) {
            evaluate([...parts], total, "B");
        }
    });
"""


class CentScenarios(unittest.TestCase):
    def test_strict_filter_needs_zero_and_positive_in_the_same_input(self):
        source = RULE.replace("lines.filter", "kept.filter").replace("const green", """
            const kept = lines.filter(x => x.kind && x.units > 0)
                .map(x => ({kind: x.kind, units: x.units}));
            const green""")
        cases = CASES + """
            test("separados", () => {
                evaluate([line("J", 0)], 0);
                evaluate([line("G", 2)], 2);
            });
        """
        label = "uma parcela com units zero e outra positiva"

        def check(code, extra=""):
            row, = audit(project({"rule.ts": code, "tests/flow.test.ts": cases + extra}))
            return statuses(row)

        self.assertEqual(check(source)[label], "missing")
        together = 'test("juntos", () => evaluate([line("J", 0), line("G", 2)], 2));'
        self.assertEqual(check(source, together)[label], "observed")
        self.assertEqual(check(source, together.replace('"J", 0', '"J", dynamic()'))[label], "unknown")
        for condition in ("x.units >= 0", "x.other > 0", "another.units > 0"):
            self.assertNotIn(label, check(source.replace("x.units > 0", condition)))

    def test_sums_use_partition_not_just_total(self):
        files = {"rule.ts": RULE, "tests/flow.test.ts": CASES}
        row, = audit(project(files))
        cases = statuses(row)
        self.assertEqual(row["name"], "assess")
        self.assertEqual(cases["misto com falta de 1 centavo"], "missing")
        self.assertEqual(cases["sem G, soma = n + 1 centavo"], "missing")
        self.assertEqual(cases["demais parcelas = n + 1 centavo mesmo com G"], "observed")
        self.assertEqual(cases["misto com sobra de 1 centavo em G"], "observed")
        self.assertEqual(cases["misto com soma igual a n"], "observed")
        self.assertEqual(cases["sem G com falta de 1 centavo"], "observed")
        self.assertEqual(cases["route = B"], "observed")
        self.assertEqual(cases["arredondamento de fração de centavo"], "observed")
        files["tests/flow.test.ts"] += """
            test('misto', () => {
                evaluate([line("G", .24), line("G", .25), line("J", .5)], 1);
            });
        """
        row, = audit(project(files))
        self.assertEqual(statuses(row)["misto com falta de 1 centavo"], "observed")
        self.assertEqual(statuses(row)["várias parcelas de G"], "observed")

    def test_unrelated_units_or_partition_do_not_create_cent_scenarios(self):
        for code in (RULE.replace("* 100", "* 10"), RULE.replace('!== "G"', '!== "F"'),
                     RULE.replace("rest > limit", "rest > 2"), RULE.replace("split(xs, n)", "split(xs, 0)")):
            row, = audit(project({"rule.ts": code, "tests/flow.test.ts": CASES}))
            self.assertFalse(any("centavo" in name for name in statuses(row)))
