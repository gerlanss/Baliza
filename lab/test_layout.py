"""Synthetic snapshots, usage ledgers and replay frames. No staged application."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import zlib

from lab import director, replay, report
from lab.layout import build, changes, signals


def note(body, prefix="#"):
    return f"{prefix} baliza:links[{sha256(body.encode()).hexdigest()[:12]}] {body}"


def response(phase, write=500):
    costs = dict(cost_input=(7500 - (write or 0)) * 100, cost_cached=25_000,
                 cost_write=(write or 0) * 125, cost_output=500_000)
    return dict(phase=phase, at=1000 + phase, input=10_000, cached=2500, cache_write=write,
                output=1000, reasoning=700, total=11_000, cost=sum(costs.values()), **costs)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory(prefix="layout-fixture-", dir=Path(__file__).resolve().parent)
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)

    def archive(self, n, arm, files):
        with ZipFile(self.home/f"phase-{n}-{arm}.zip", "w") as archive:
            for path, source in files.items():
                archive.writestr(path, source)

    def test_signals_distinguish_rules_from_literals(self):
        code = """class Service:
    def do_POST(self):
        db.execute("redacted")
        if path == '/api/appointments':
            if start < end: return False
        if capacity > 0: return True

def refund_item(amount):
    return amount - 1

def alerts(p, threshold):
    return p['stock'] <= threshold
"""
        self.assertEqual(signals(code), ("HTTP", "SQL", "Appointments", "Sales", "Stock", "Reorder"))
        self.assertEqual(signals('"""sales stock reorder db.execute()"""\n# do_POST'), ())
        self.assertEqual(signals("if path == '/sales': pass\nif duration > 0: pass"), ())
        self.assertEqual(signals("def sales(query):\n    db.execute('SELECT ' + query)"), ("SQL",))
        self.assertEqual(signals("def broken("), ("Parse unavailable",))

    def test_paths_are_escaped_and_code_never_leaks(self):
        self.archive(1, "A", {
            "web/a<&>.js": "PRIVATE_TEXT",
            "app.py": 'raise AssertionError("PRIVATE_TEXT")',
            "src/data.py": 'db.execute("PRIVATE_TEXT")',
            "tests/test_app.py": "def test_appointment(): pass",
            "README.md": "PRIVATE_TEXT", "docs/demo.py": "", ".trial/run.py": "",
            "https://unsafe.test/app.py": "", "../other.py": "",
        })
        html = build(self.home)
        self.assertTrue(html.startswith('<section id="layout">') and html.endswith("</section>"))
        self.assertIn("web/a&lt;&amp;&gt;.js", html)
        self.assertIn("src/data.py", html)
        self.assertIn("tests/test_app.py", html)
        self.assertLess(html.index("Production"), html.index("Tests"))
        self.assertLess(html.index("Tests"), html.index("tests/test_app.py"))
        for disallowed in ("PRIVATE_TEXT", "AssertionError", "README.md", "docs/demo.py",
                           "unsafe.test", "other.py", ".trial"):
            self.assertNotIn(disallowed, html)

    def test_cochanges_count_code_but_keep_managed_edits_separate(self):
        first = {"app.py": "x = 1\n", "api.py": "print(1)", "old.py": "", "web/site.js": "run()",
                 "tests/test_app.py": "pass"}
        second = {"app.py": "x = 2\n", "api.py": note("Uses app.py") + "\nprint(1)",
                  "new.py": "", "web/site.js": note("Uses app.py", "//") + "\nrun()",
                  "tests/test_app.py": "def test_one(): pass"}
        self.archive(1, "A", first)
        self.archive(2, "A", second)
        transition = build(self.home).split("Phase 1 → 2")[1].split("Phase 2 → 3")[0]
        self.assertIn("3 production files changed", transition)
        self.assertIn("Note only", transition)
        self.assertNotIn("tests/test_app.py", transition)
        for path in ("app.py", "new.py", "old.py", "api.py", "web/site.js"):
            self.assertIn(path, transition)
        for line in (note("Uses app.py") + " altered", '"""' + note("Uses app.py") + '"""'):
            self.assertEqual(changes({"api.py": []}, {"api.py": [line]}), {"Edited": ["api.py"]})

    def test_no_shared_baseline_across_missing_phase(self):
        self.assertIn("No readable phase archives", build(self.home))
        self.archive(1, "B", {"x.py": "a = 1"})
        (self.home/"phase-2-B.zip").write_bytes(b"truncated")
        self.archive(3, "B", {"x.py": "a = 2"})
        html = build(self.home)
        self.assertEqual(html.count("Comparison unavailable"), 6)
        self.assertIn("Phase 3 · Folders", html)

    def test_usage_aggregates_confirmed_responses_and_preserves_unknown_writes(self):
        for arm in "AB":
            rows = [response(n) for n in range(1, 5)]
            if arm == "B":
                rows.extend([response(4, None), response(4, 0)])
            book = dict(entries=rows, cache_key="PRIVATE_TEXT", hold=10_000 if arm == "B" else 0)
            (self.home / f"usage-{arm}.json").write_text(json.dumps(book))
        usage, warnings = report.api_usage(self.home)
        self.assertEqual(len(warnings), 1)
        self.assertIn("reservation", warnings[0])
        self.assertEqual(usage[0, "A"]["total"], 44_000)
        self.assertEqual(usage[0, "A"]["cache_write"], 2000)
        self.assertEqual(usage[4, "B"]["requests"], 3)
        self.assertEqual(usage[4, "B"]["reasoning"], 2100)
        self.assertEqual(usage[4, "B"]["cost"], 3_837_500)
        self.assertIsNone(usage[0, "B"]["cache_write"])
        self.assertIsNone(usage[4, "B"]["cache_write"])
        self.assertEqual(usage[1, "B"]["cache_write"], 500)
        html = report.report(self.home)
        self.assertIn('href="#usage"', html)
        self.assertIn("$0.0038375", html)
        self.assertIn("$0.01285", html)
        self.assertNotIn("PRIVATE_TEXT", html)
        self.assertEqual(report.usd(10), "$0.00000001")

    def test_invalid_usage_is_not_silently_counted(self):
        for bad in (dict(total=10_000), dict(reasoning=1001), dict(cache_write=8000),
                    dict(cost=0), dict(phase=True), dict(output=1.5)):
            invalid = dict(response(1), **bad)
            (self.home / "usage-A.json").write_text(json.dumps(dict(entries=[invalid])))
            usage, warnings = report.api_usage(self.home)
            self.assertFalse(usage)
            self.assertIn("Inconsistent", warnings[0])
            self.assertIn("unavailable", warnings[1])

    def test_replay_uses_recorded_meter_and_skips_queued_frames(self):
        gates = self.home / "A/.trial"
        gates.mkdir(parents=True)
        (gates / "go1").write_text("1000")
        (gates / "go2").write_text("1020")
        with closing(sqlite3.connect(self.home / "timeline.db")) as db:
            db.execute("create table frames (t real, state blob)")
            for t, n in ((0, 1), (5, 2), (20.1, 2), (25, 3)):
                arm = dict(file="app.py")
                if t:
                    arm.update(draft=True, draft_lines=27)
                    arm["meter"] = dict(status="running", input=123, cost=.1, cache_write=None,
                                        pending_input=5, pending_output=7, pending_cost=.0002,
                                        cost_write=0, requests=True, limit=3, reserved=.25, extra="PRIVATE_TEXT")
                state = json.dumps(dict(A=arm, B={}, phase=n)).encode()
                db.execute("insert into frames values (?,?)", (t, zlib.compress(state)))
            db.commit()
        data = replay.recording(self.home)
        self.assertEqual(data["starts"], {1: 0, 2: 20.1, 3: 25})
        self.assertNotIn("meter", data["frames"][0][1]["A"])
        recorded = data["frames"][2][1]["A"]
        self.assertIs(recorded["draft"], True)
        self.assertEqual(recorded["draft_lines"], 27)
        self.assertNotIn("draft", data["frames"][0][1]["A"])
        self.assertIsNone(recorded["m"]["largest"])
        self.assertNotIn("draft_lines", replay.panel({"draft": True}, replay.Photos(self.home)))
        self.assertFalse(replay.panel({"draft": False}, replay.Photos(self.home))["draft"])
        m = recorded["meter"]
        self.assertNotIn("limit", m)
        self.assertNotIn("reserved", m)
        self.assertEqual((m["input"], m["pending_output"], m["pending_cost"]), (123, 7, .0002))
        self.assertIsNone(m["cache_write"])
        self.assertIsNone(m["cost_write"])
        self.assertIsNone(m["requests"])
        self.assertNotIn("PRIVATE_TEXT", replay.html(data))

    def test_narration_keeps_reported_tokens_and_estimated_dollars_separate(self):
        for arm in "AB":
            rows = [response(n, 500 if arm == "A" else None) for n in range(1, 5)]
            (self.home / f"usage-{arm}.json").write_text(json.dumps(dict(entries=rows)))
        tokens, breakdown, costs = list(director.usage_cards(self.home))
        self.assertIn(["Total tokens", "44,000", "44,000"], tokens[3])
        self.assertIn(["Reasoning tokens", "2,800", "2,800"], breakdown[3])
        self.assertIn(["Cache writes", "2,000", "—"], breakdown[3])
        self.assertIn(["Total estimated cost", "$0.00515", "$0.0051"], costs[3])
        self.assertIn(["Cache writes", "$0.00025", "—"], costs[3])
        self.assertNotIn("$", str(tokens))
        self.assertNotIn("reasoning tokens", str(costs).lower())

    def test_narration_skips_unverified_probes_and_missing_photos(self):
        self.archive(4, "A", {"app.py": "", "src/api/routes.py": "", "tests/regression/cases.py": ""})
        data, _ = report.collect(self.home)
        data[4, "B"].update(output={"total": [4, 30, 155]}, control="Pass")
        data[4, "B"][report.PROBES[1]] = "Unverified"
        with patch.object(director, "RUN", self.home):
            script = list(director.script(data, [100, 5000], [], False))
        self.assertNotIn("Three defects", str(script))
        self.assertNotIn("Test sensitivity", str(script))
        self.assertNotIn(" /  Browser", str(script))
        self.assertIn("GPT-6.1 Terra", str(script))
        self.assertIn("API", str(script))
        self.assertIn(["Characters returned", "—", "155"], [row for item in script for row in item[3]])
        self.assertEqual(director.folder_counts(self.home, "A"), dict(root=1, depth=2, nested=1, folders=2))
        self.assertEqual(director.folder_counts(self.home, "B"), {})
        data[4, "B"][report.PROBES[1]] = "0 / 1"
        self.assertIn([report.PROBES[1], "—", "0 / 1"], director.probe_card(data, 4)[3])

    def test_footage_stays_inside_recording_and_uses_paired_times(self):
        data = {(1, "A"): dict(start=1000, elapsed=205), (1, "B"): dict(start=1001, elapsed=201)}
        self.assertEqual(director.footage_window(data, 1, 1000, [300, 200_000]), (.3, 200, 2))
        self.assertIsNone(director.footage_window(data, 2, 1000, [300, 200_000]))
        self.assertIsNone(director.footage_window(data, 1, None, [300, 200_000]))

    def test_first_browser_and_managed_summaries_are_independent(self):
        ui = self.home / "ui/1"
        ui.mkdir(parents=True)
        (ui / "report.json").write_text(json.dumps({"A": {"passed": 3, "total": 3}}))
        (ui / "first.json").write_text(json.dumps({"B": {"passed": 2, "total": 3}}))
        rows, _ = report.collect(self.home)
        self.assertNotIn("first_browser", rows[1, "A"])
        self.assertEqual(rows[1, "A"]["browser"], "3 / 3")
        self.assertEqual(rows[1, "B"]["first_browser"], "2 / 3")
        notes = report.documentation({
            "app.py": [note("Uses lib.py"), "# detail", note("Summary").replace(":links", ":doc")],
            "lib.py": [note("Summary").replace(":links", ":doc") + " changed"],
            "web.js": [note("Uses app.py", "//").replace(":links", ":doc")],
        })
        self.assertEqual((notes["managed_links"], notes["managed_docs"]), (1, 2))
        self.assertEqual((notes["py_comments"], notes["web_comments"]), (2, 0))
        activity = report.event_metrics([dict(event="consult", name="organize", code=0),
                                         dict(event="organize", applied=True, count=4)])
        self.assertEqual(activity["commands"]["organize"], 1)
        self.assertEqual(activity["moves"], 4)

    def test_four_phase_report_as_package_and_standalone_script(self):
        for phase in range(1, 5):
            for arm in "AB":
                self.archive(phase, arm, {
                    f"src/{arm}/inventory/stock.py": f"def stock(n): return n - {phase}\n# PRIVATE_TEXT",
                    "tests/inventory/test_stock.py": "def test_stock(): pass",
                })
        html = report.report(self.home)
        self.assertEqual(html.count('<section id="layout">'), 1)
        self.assertNotIn('<section id="usage">', html)
        self.assertIn('href="#layout"', html)
        self.assertIn("With Baliza 1.0.6", html)
        self.assertIn("4 of 4 paired snapshots available", html)
        self.assertIn("Phase 3 → 4", html)
        self.assertIn("tests/inventory/test_stock.py", html)
        for arm in "AB":
            self.assertIn(f"src/{arm}/inventory/stock.py", html)
        self.assertNotIn("PRIVATE_TEXT", html)
        # Use the direct script import path, then redirect main to the synthetic ZIPs.
        module = Path(report.__file__).resolve()
        with patch.object(sys, "path", [str(module.parent), *sys.path]), patch.dict(sys.modules):
            script = runpy.run_path(str(module))
        main = script["main"]
        with patch.dict(main.__globals__, HOME=self.home), patch("builtins.print"), \
                patch.object(Path, "write_text", autospec=True) as write:
            main()
        write.assert_called_once_with(self.home/"Pawline-Report.html", html, encoding="utf-8")
