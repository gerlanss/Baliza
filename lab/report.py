"""Build the offline study report with python -B lab/report.py.

Read only archived code and local evidence. The report includes escaped relative
source paths, never source text, command output or free-form event content.
"""

import ast
from collections import Counter
import difflib
import hashlib
from html import escape
import json
import math
import io
import tokenize
import sqlite3
import zlib
from contextlib import closing
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import layout
    from .metrics import inspect_tree
else:
    import layout
    from metrics import inspect_tree


HOME = Path(__file__).resolve().parents[1] / "build" / "Pawline-Terra-61-API"
PHASES = {1: "Open the clinic", 2: "Expand", 3: "Change rules", 4: "Handoff"}
REFERENCE_VERSION = "1.0.6"
ARMS = {"A": "Without Baliza", "B": f"With Baliza {REFERENCE_VERSION}"}
COMMANDS = ("impact", "review", "maintain", "health", "scan", "debt", "scenarios", "explain", "mutate", "organize")
CHANNELS = {"read": "Source reads", "find": "Literal searches", "files": "File lists",
            "consult": "Baliza queries", "hooks": "Nonempty hook replies"}
PROBES = ("Adjacent bookings", "Stock adjustment to zero", "Sale of final unit")
NANO = 1_000_000_000
TOKEN_FIELDS = ("input", "cached", "output", "reasoning", "total")
COST_FIELDS = ("cost_input", "cost_cached", "cost_write", "cost_output")


def number(n):
    return type(n) in (float, int) and 0 <= n <= 2**53 and math.isfinite(n)


def display(n):
    if n is None:
        return "—"
    return f"{n:,}" if type(n) is int else escape(str(n))


def clock(seconds):
    if not number(seconds):
        return None
    minutes, sec = divmod(round(seconds), 60)
    return f"{minutes}:{sec:02d}"


def seconds_text(seconds):
    return f"{seconds:.2f} s" if number(seconds) else None


def load(path, lines=False):
    """Allow a missing phase, an empty file or a partial trailing log record."""
    empty = [] if lines else {}
    if path.resolve() != path or not path.is_file():
        return empty
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = []
    for part in text.splitlines() if lines else [text]:
        try:
            obj = json.loads(part)
        except ValueError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows if lines else next(iter(rows), {})


def valid_usage(row):
    """Check each response separately so offsets cannot hide an inconsistent total."""
    if not isinstance(row, dict):
        return False
    keys = ("phase", *TOKEN_FIELDS, *COST_FIELDS, "cost")
    if not all(type(row.get(k)) is int and number(row[k]) for k in keys):
        return False
    written = row.get("cache_write")
    if written is not None and (type(written) is not int or not number(written)):
        return False
    return (row["phase"] in PHASES and number(row.get("at"))
            and row["cached"] + (written or 0) <= row["input"]
            and row["reasoning"] <= row["output"]
            and row["total"] == row["input"] + row["output"]
            and row["cost"] == sum(row[k] for k in COST_FIELDS))


def retry_summary(attempts):
    """Scheduled backoff is part of elapsed time. Never treat it as a new response."""
    if not isinstance(attempts, list) or any(
        not isinstance(r, dict) or not number(r.get("delay")) or type(r.get("uncertain")) is not bool
        for r in attempts
    ):
        return {}
    return dict(retries=len(attempts), count_retries=sum(r.get("kind") == "count" for r in attempts),
                retry_seconds=sum(r["delay"] for r in attempts),
                uncertain=sum(r["uncertain"] for r in attempts))


def api_usage(home):
    """Return confirmed responses by (phase, arm), with 0 for all phases, in nano-USD."""
    paths = {arm: home / f"usage-{arm}.json" for arm in ARMS}
    usage, warnings = {}, []
    if not any(path.is_file() for path in paths.values()):
        return usage, warnings
    for arm, path in paths.items():
        book = load(path)
        entries = book.get("entries")
        if not isinstance(entries, list):
            warnings.append(f"{arm} · Model usage ledger unavailable.")
            continue
        if book.get("hold"):
            warnings.append(f"{arm} · A request reservation remains unresolved. Totals exclude it.")
        retry = retry_summary(book.get("retries", []))
        if not retry:
            warnings.append(f"{arm} · Retry timing unavailable.")
        elif retry["retries"]:
            warnings.append(f"{arm} · Scheduled retries {retry['retries']}, including "
                            f"{retry['count_retries']} for input counting. Scheduled delay "
                            f"{retry['retry_seconds']} s. Attempts with unconfirmed usage "
                            f"{retry['uncertain']}. Totals include only responses with usage data.")
        if not all(valid_usage(row) for row in entries):
            warnings.append(f"{arm} · Inconsistent response data. Model usage totals are withheld.")
            continue
        if not entries:
            warnings.append(f"{arm} · No responses with confirmed usage yet.")
        for phase in (0, *PHASES):
            rows = [row for row in entries if not phase or row["phase"] == phase]
            if not rows:
                continue
            totals = {k: sum(row[k] for row in rows) for k in (*TOKEN_FIELDS, *COST_FIELDS, "cost")}
            totals["requests"] = len(rows)
            images = [row for row in rows if row.get("kind") == "image"]
            totals["images"] = len(images)
            totals["cost_images"] = sum(row["cost"] for row in images)
            totals["image_tokens"] = sum(row["total"] for row in images)
            text = [row for row in rows if row.get("kind", "text") == "text"]
            if len(text) + len(images) == len(rows):
                dev = {k: sum(row[k] for row in text) for k in (*TOKEN_FIELDS, *COST_FIELDS, "cost")}
                dev["cache_write"] = (sum(row["cache_write"] for row in text)
                                      if all(row.get("cache_write") is not None for row in text) else None)
                dev["requests"] = len(text)
                totals["development"] = dev
            else:
                warnings.append(f"{arm} · Unknown request type. Development totals withheld.")
            if not phase:
                totals.update(retry)
            totals["cache_write"] = (sum(row["cache_write"] for row in rows)
                                     if all(row.get("cache_write") is not None for row in rows) else None)
            usage[phase, arm] = totals
    return usage, warnings


def usd(nano):
    if nano is None:
        return "—"
    whole, fraction = divmod(nano, NANO)
    digits = f"{fraction:09d}".rstrip("0").ljust(4, "0")
    return f"${whole:,}.{digits}"


def development_table(usage):
    rows=[]
    for phase in (0, *PHASES):
        label=f"Phase {phase}" if phase else "Overall"
        for arm in ARMS:
            row=usage.get((phase,arm),{})
            dev=row.get("development")
            if not dev:
                continue
            rows.append(f'<tr class="{arm}"><th scope="row"><em>{arm}</em> {label}</th>'
                        f'<td>{display(dev["requests"])}</td><td>{display(dev["input"])}</td>'
                        f'<td>{display(dev["output"])}</td><td>{display(dev["total"])}</td>'
                        f'<td><b>{usd(dev["cost"])}</b></td><td>{usd(row["cost_images"])}</td>'
                        f'<td>{usd(row["cost"])}</td></tr>')
    if not rows:
        return ""
    return f"""<h2>Development cost excluding image generation</h2>
      <p>The text model handled planning, code, documentation, testing and repairs. Its usage also
      includes the conversation around tool calls. We cannot isolate only the tokens spent writing code.
      Both agents could request images. Each chose independently. This run cannot establish whether
      Baliza influenced that choice. The recorded dashboard shows all charges together.</p>
      <div class="sheet" role="region" aria-label="Development cost" tabindex="0">
      <table><thead><tr><th>Release</th><th>Text calls</th><th>Text input</th><th>Text output</th>
      <th>Text tokens</th><th>Development</th><th>Images</th><th>All charges</th></tr></thead>
      <tbody>{''.join(rows)}</tbody></table></div>"""


def usage_table(usage):
    rows = []
    for phase in (0, *PHASES):
        label = f"Phase {phase}" if phase else "Overall"
        rows.append('<tbody>')
        for arm in ARMS:
            values = usage.get((phase, arm), {})
            cells = [f'<th scope="row"><em>{arm}</em> {label}</th>', f'<td>{display(values.get("requests"))}</td>']
            for key in (*TOKEN_FIELDS[:2], "cache_write", "output", "reasoning", "images", "total"):
                tokens = values.get(key)
                fee = values.get({"cache_write": "cost_write", "total": "cost"}.get(key, "cost_" + key))
                cost = usd(fee)
                if key == "reasoning" and tokens is not None:
                    cost = "In output"
                if key == "cache_write" and tokens is None and not fee:
                    cost = "—"
                if key == "input" and fee is not None:
                    cost = "Base " + cost
                cells.append(f'<td>{display(tokens)}<small>{cost}</small></td>')
            rows.append(f'<tr class="{arm}">{"".join(cells)}</tr>')
        rows.append('</tbody>')
    combined = ""
    if all((0, arm) in usage for arm in ARMS):
        cost = sum(usage[0, arm]["cost"] for arm in ARMS)
        combined = f'<p class="combined">Combined cost for both arms <b>{usd(cost)}</b></p>'
    return f"""<section id="usage"><div class="eyebrow">Model API · Confirmed responses</div>
      {development_table(usage)}
      <h2>Token usage and calculated cost</h2>
      <p>Each cell shows a count and its charge in USD. The Images column shows generated images
      and their cost. All totals already include image requests. Input includes cache reads and
      writes. The base charge covers the remaining input. Output includes reasoning.
      Total tokens equal input plus output.</p>
      <div class="sheet" role="region" aria-label="Model API usage" tabindex="0">
      <table><thead><tr><th scope="col">Release</th><th scope="col">Responses</th>
      <th scope="col">Input</th><th scope="col">Cache read</th><th scope="col">Cache write</th>
      <th scope="col">Output</th><th scope="col">Reasoning</th><th scope="col">Images</th><th scope="col">Total</th></tr></thead>
      {"".join(rows)}</table></div>{combined}
      <p>The lab applies the recorded tariff to each response and sums charges in billionths of
      a dollar. The amounts exclude reservations and streaming estimates. Billing adjustments
      may change the invoice. Each overall row includes all recorded phases for that arm.
      A dash in cache writes means at least one response omitted the count.</p>
      <p>GPT-6.1 Terra tariff per million tokens in USD · Base input $1.00, cache reads $0.05,
      30-minute writes $1.25, 12-hour writes $2.50 and output $5.00. Above 272,000 input tokens
      in one request, input and cache rates double and output costs $7.50 per million.
      Image requests use the image model’s separate rates.
      <a href="https://developers.openai.com/api/docs/pricing">OpenAI model pricing</a></p></section>"""


def documentation(source):
    """Separate docstrings and comments, counting only production source."""
    counts = dict(py_comments=0, module_docs=0, function_docs=0, class_docs=0, web_comments=0,
                  linked_files=0, managed_links=0, managed_docs=0)
    for name, lines in source.items():
        text = "\n".join(lines)
        notes = []
        # Share checksum and comment-location checks with the folder comparison.
        effective = layout.effective(name, lines)
        managed = Counter(lines) - Counter(effective) if effective is not lines else {}
        for line, amount in managed.items():
            counts["managed_docs" if " baliza:doc[" in line else "managed_links"] += amount
        if name.endswith(".py"):
            try:
                tree = ast.parse(text, filename="")
                tokens = tokenize.generate_tokens(io.StringIO(text).readline)
                notes.extend(tok.string for tok in tokens if tok.type == tokenize.COMMENT)
                counts["py_comments"] += len(notes) - sum(managed.values())
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        key = "function_docs"
                    elif isinstance(node, ast.ClassDef):
                        key = "class_docs"
                    elif isinstance(node, ast.Module):
                        key = "module_docs"
                    else:
                        continue
                    if value := ast.get_docstring(node):
                        counts[key] += 1
                        notes.append(value)
            except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
                continue
        elif name.endswith((".js", ".css", ".html")):
            notes.extend(re.findall(r"(?m)^[ \t]*(?://|/\*|<!--).*",text))
            counts["web_comments"] += len(notes) - sum(managed.values())
        mentions = {s.rstrip(".") for s in re.findall(r"[\w.@/-]+", "\n".join(notes))}
        counts["linked_files"] += int(any(p in source and p!=name for p in mentions))
    return counts


def source_snapshot(path):
    """Calculate static measures from the phase ZIP, using a common production scope."""
    if not path.is_file() or path.resolve() != path:
        return {}, None
    try:
        with ZipFile(path) as bundle:
            raw = {f.filename: bundle.read(f) for f in bundle.infolist() if not f.is_dir()}
    except BadZipFile:
        return {}, None
    text = {name: data.decode("utf-8-sig", errors="replace") for name, data in raw.items()}
    analysis = inspect_tree(text)
    details = analysis["details"]
    src = {name: text[name].splitlines() for name in details["module_lines"]}
    sizes = sorted((len(raw[name]) for name in src), reverse=True)
    spans = []
    for name in src:
        if name.endswith(".py") and name not in details["parse_errors"]:
            nodes = ast.walk(ast.parse(text[name], filename=""))
            spans.extend(n.end_lineno - n.lineno + 1 for n in nodes
                         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    result = {k: analysis[k] for k in ("prod", "lines", "largest", "functions", "complexity",
                                       "duplicates", "cycles", "tests")}
    result.update(
        bytes=sum(sizes), sizes=sizes, largest_bytes=max(sizes, default=0),
        python_bytes=sum(len(raw[k]) for k in src if k.lower().endswith(".py")),
        longest=max((len(line) for lines in src.values() for line in lines), default=0),
        function=max(spans, default=0), imports=len(analysis["edges"]),
        errors=len(details["parse_errors"]), archive_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    if result["bytes"]:
        result["share"] = f'{result["largest_bytes"] / result["bytes"]:.1%}'
    result["web_bytes"] = result["bytes"] - result["python_bytes"]
    result.update(documentation(src))
    return result, src


def changes(before, after):
    if before is None or after is None:
        return {}
    edited = added = removed = 0
    for name in before.keys() | after.keys():
        if before.get(name) == after.get(name):
            continue
        edited += 1
        diff = difflib.SequenceMatcher(None, before.get(name, []), after.get(name, []), autojunk=False)
        for tag, i, j, k, end in diff.get_opcodes():
            if tag != "equal":
                removed += j - i
                added += end - k
    return dict(edited=edited, added=added, removed=removed, churn=added + removed)


def measured_output(events):
    """Aggregate only counters emitted by the phase 4 command relay."""
    totals = {k: [0, 0, 0] for k in (*CHANNELS, "total")}
    for e in events:
        if e.get("phase") != 4 or not all(type(e.get(k)) is int and e[k] >= 0 for k in ("lines", "chars")):
            continue
        kind = e.get("event")
        if kind == "context" and e.get("name") in ("read", "find", "files"):
            key = e["name"]
        elif kind == "consult":
            key = "consult"
        elif kind in ("SessionStart", "PostToolUse", "Stop") and e["chars"]:
            key = "hooks"
        else:
            continue
        for target in (key, "total"):
            totals[target][0] += 1
            totals[target][1] += e["lines"]
            totals[target][2] += e["chars"]
    return totals if totals["total"][0] else {}


def event_metrics(events):
    result = {}
    if not events:
        return result
    starts = [e["time"] for e in events if e.get("event") == "start" and number(e.get("time"))]
    if starts:
        result["start"] = start = min(starts)
        for i, event in enumerate(events):
            if event.get("event") == "edit" and number(event.get("time")) and event["time"] >= start:
                result["first_edit"] = clock(event["time"] - start)
                result["early_reads"] = sum(e.get("event") == "context" and e.get("name") == "read"
                                            for e in events[:i])
                break
        ends = [e["time"] for e in events if e.get("event") == "finish"
                and number(e.get("time")) and e["time"] >= start]
        if ends:
            result.update(initial=min(ends) - start, elapsed=max(ends) - start, finishes=len(ends))
    runs = [e for e in events if e.get("event") == "tested"]
    if runs:
        first = runs[0]
        if type(first.get("count")) is int and first["count"] > 0 and type(first.get("code")) is int:
            result["first_unit"] = f"{first['count']} · {'pass' if first['code']==0 else 'fail'}"
        last = runs[-1]
        if type(last.get("count")) is int and last["count"] > 0:
            result["unit"] = f'{last["count"]:,} · ' + ("pass" if last.get("code") == 0 else "failed")
        else:
            result["unit"] = "Unverified"
    consultations = [e for e in events if e.get("event") == "consult"]
    organizations = [e for e in events if e.get("event") == "organize" and e.get("applied") is True]
    notes = [e for e in events if e.get("event") in ("PostToolUse", "Stop") and e.get("response")]
    result.update(
        runs=len(runs), requests=len(consultations), output=measured_output(events),
        successful=sum(e.get("code") == 0 for e in consultations),
        commands=Counter(e["name"] for e in consultations if e.get("name") in COMMANDS),
        organizations=len(organizations),
        moves=sum(e["count"] for e in organizations if type(e.get("count")) is int and e["count"] >= 0),
        edit_notes=sum(e["event"] == "PostToolUse" for e in notes),
        stop_notes=sum(e["event"] == "Stop" for e in notes),
        reviews=sum(e.get("event") == "review" for e in events),
    )
    return result


def ratio(report):
    passed, total = report.get("passed"), report.get("total")
    if type(passed) is int and type(total) is int and 0 <= passed <= total and total > 0:
        return f"{passed} / {total}"
    return None


def checks(report):
    return {row["name"]: row["ok"] for row in report.get("checks", [])
            if isinstance(row, dict) and isinstance(row.get("name"), str) and type(row.get("ok")) is bool}


def verdict(home, score):
    name = score.get("file")
    if not isinstance(name, str) or not re.fullmatch(r"verdicts/[\w.-]+\.json", name):
        return {}
    detail = load(home / name)
    if all(detail.get(k, score[k]) == score[k] for k in ("arm", "phase", "total", "passed")):
        return detail
    return {}


def compare_scores(home, scores, row, warnings):
    if not scores:
        return {}
    attempts = [verdict(home, score) for score in scores]
    final = attempts[-1]
    row.update(first=ratio(scores[0]), final=ratio(scores[-1]), attempts=len(scores))
    if not all(attempts):
        warnings.append("Some API totals lack a matching detailed verdict.")
    if final.get("archive_sha256") and row.get("archive_hash") != final["archive_sha256"]:
        warnings.append("The phase ZIP is missing or differs from the last API archive, including tests and docs.")
    if all(number(s.get("seconds")) for s in scores):
        row["validation"] = sum(s["seconds"] for s in scores)
    end = scores[-1].get("time")
    if number(end) and "elapsed" in row:
        if end >= row["start"] + row["elapsed"]:
            row["validated"] = end - row["start"]
        else:
            warnings.append("The last API score predates the last submission.")
    first_checks, final_checks = checks(attempts[0]), checks(final)
    if len(first_checks) == scores[0]["total"] and len(final_checks) == scores[-1]["total"]:
        shared = first_checks.keys() & final_checks.keys()
        row["fixed"] = sum(not first_checks[c] and final_checks[c] for c in shared)
        row["regressed"] = sum(first_checks[c] and not final_checks[c] for c in shared)
    return final


def probe_metrics(probe):
    if not probe:
        return {}
    result = {}
    for name in ("single_use_reset", "restart_from_sqlite_snapshot"):
        state = probe.get("data", {}).get(name)
        if type(state) is bool:
            result[name] = "Pass" if state else "Failed"
        elif probe.get("data_error"):
            result[name] = "Unverified"
    if "control" in probe:
        result["control"] = "Pass" if probe["control"] == "passed" else "Unverified"
    if probe.get("cases"):
        result["unverified"] = 0
    for name in PROBES:
        cases = [c for c in probe.get("cases", []) if c.get("name") == name]
        outcomes = [c.get("result") for c in cases if c.get("observed") is True
                    and c.get("result") in ("caught", "survived") and result.get("control") == "Pass"]
        if cases:
            result[name] = f'{outcomes.count("caught")} / {len(outcomes)}' if outcomes else "Unverified"
            if len(cases) != len(outcomes):
                result["unverified"] = result.get("unverified", 0) + len(cases) - len(outcomes)
    return result


def collect(home):
    scores = load(home / "scores.jsonl", lines=True)
    records, warnings = {}, []
    for arm in ARMS:
        events = load(home / arm / ".trial/events.jsonl", lines=True)
        before = None
        for phase in PHASES:
            notes = []
            row, src = source_snapshot(home / f"phase-{phase}-{arm}.zip")
            row.update(changes(before, src))
            before = src
            if row.get("errors"):
                notes.append("Some Python files could not be parsed. Static counts are partial.")
            row.update(event_metrics([e for e in events if e.get("phase") == phase]))
            runs = [s for s in scores if s.get("arm") == arm and s.get("phase") == phase and ratio(s)]
            final = compare_scores(home, runs, row, notes)
            ui = load(home / f"ui/{phase}/report.json").get(arm, {})
            first_ui = load(home / f"ui/{phase}/first.json").get(arm, {})
            if isinstance(first_ui, dict) and (initial_browser := ratio(first_ui)):
                row["first_browser"] = initial_browser
            if ratio(ui):
                row["browser"] = ratio(ui)
                for mode in ("desktop", "mobile"):
                    values = [ok for name, ok in checks(ui).items() if name.startswith(mode + " ")]
                    if values:
                        row[mode] = f"{sum(values)} / {len(values)}"
            initial_upgrade = load(home / f"migration-{phase}-first.json").get(arm, {}).get("pass")
            if type(initial_upgrade) is bool:
                row["first_upgrade"] = "Pass" if initial_upgrade else "Failed"
            migration = load(home / f"migration-{phase}.json").get(arm, {}).get("pass")
            if type(migration) is bool:
                row["upgrade"] = "Pass" if migration else "Failed"
            probe = load(home / f"probes-{phase}.json").get(arm, {})
            row.update(probe_metrics(probe))
            for kind, detail in [("Browser", ui), ("Probe", probe)]:
                if final.get("hash") and detail.get("hash") and final["hash"] != detail["hash"]:
                    notes.append(kind + " checks used a different runtime snapshot from the last API run.")
            warnings.extend(f"Phase {phase}, {arm} · {note}" for note in notes)
            records[phase, arm] = row
    return records, warnings


def matrix(rows, groups, title):
    header = "".join(f'<th colspan="2" scope="colgroup"><small>0{n}</small>{name}</th>'
                     for n, name in PHASES.items())
    arms = "".join(f'<th class="{arm}" scope="col">{arm}</th>' for _ in PHASES for arm in ARMS)
    html = [f'<div class="sheet" role="region" aria-label="{title}" tabindex="0"><table>'
            f'<thead><tr><th rowspan="2">{title}</th>{header}</tr><tr>{arms}</tr></thead>']
    for group, measures in groups:
        html.append(f'<tbody><tr class="band"><th scope="rowgroup">{group}</th><td colspan="8"></td></tr>')
        for key, label in measures:
            html.append(f'<tr><th scope="row">{label}</th>')
            for n in PHASES:
                for arm in ARMS:
                    value = rows[n, arm].get(key)
                    if key in ("initial", "elapsed", "validated"):
                        value = clock(value)
                    if key == "validation":
                        value = seconds_text(value)
                    html.append(f'<td class="{arm}{" missing" if value is None else ""}">{display(value)}</td>')
            html.append("</tr>")
        html.append("</tbody>")
    return "".join(html) + "</table></div>"


def profile(row, arm):
    sizes = row.get("sizes", [])
    parts = sizes[:6] + ([sum(sizes[6:])] if len(sizes) > 6 else [])
    bars = "".join(f'<i style="flex-grow:{size}"></i>' for size in parts if size)
    summary = "".join(f'<div><b>{display(row.get(key))}</b><span>{label}</span></div>' for key, label in
                      (("prod", "Source files"), ("function", "Longest function · lines"), ("complexity", "Max branch score")))
    return f"""<article class="profile {arm}"><h2><em>{arm}</em>{ARMS[arm]}</h2>
      <div class="big"><strong>{display(row.get("share"))}</strong>
      <span>of source bytes<br>in the largest file</span></div>
      <div class="strip" aria-hidden="true">{bars}</div>
      <div class="smallrow"><span>Largest file · {display(row.get("largest_bytes"))} B</span>
      <span>{display(row.get("bytes"))} B total</span></div><div class="facts">{summary}</div></article>"""


def timelines(rows, setup):
    phases = [n for n in PHASES if all("elapsed" in rows[n, a] for a in ARMS)]
    out = []
    if phases:
        totals = {a: sum(rows[n, a]["elapsed"] for n in phases) for a in ARMS}
        scale = max(totals.values()) or 1
        out.append('<div class="timebox"><h3>Time to last submission · paired phases</h3>')
        for a in ARMS:
            segments = "".join(f'<span style="width:{100 * rows[n, a]["elapsed"] / scale:.4f}%" '
                               f'title="Phase {n} · {clock(rows[n, a]["elapsed"])}"></span>' for n in phases)
            out.append(f'<div class="lane {a}"><em>{a}</em><div>{segments}</div><b>{clock(totals[a])}</b></div>')
        labels = " · ".join(f"{n} {PHASES[n]}" for n in phases)
        out.append(f'<p>Segments follow the shared phases in order. {labels}.</p></div>')
    setup_time = seconds_text(setup.get("setup_seconds"))
    integration = f"Baliza setup took {setup_time} before the phase clocks started." if setup_time else (
        "The Baliza setup duration was unavailable.")
    out.append(f'<p>{integration} This separate step covers integration and installation checks for B.</p>')
    return "".join(out)


def consultations(rows):
    result = []
    for arm in ARMS:
        counts = Counter()
        for phase in PHASES:
            counts.update(rows[phase, arm].get("commands", {}))
        if counts:
            tags = "".join(f"<span>{cmd} <b>× {counts[cmd]}</b></span>" for cmd in COMMANDS if counts[cmd])
            result.append(f'<div class="commands {arm}"><em>{arm}</em>{tags}</div>')
    return "".join(result)


def handoff(rows):
    out = ['<h3 class="sub">Phase 4 · Output from the local tools</h3>',
           '<div class="sheet" role="region" aria-label="Handoff output" tabindex="0"><table><thead>'
           '<tr><th rowspan="2">Recorded output</th><th colspan="3">A · Without Baliza</th>'
           '<th colspan="3">B · With Baliza</th></tr><tr>']
    for arm in ARMS:
        out.extend(f'<th class="{arm}" scope="col">{label}</th>' for label in ("Calls", "Lines", "Characters"))
    out.append('</tr></thead><tbody>')
    for key, label in (*CHANNELS.items(), ("total", "Total recorded")):
        out.append(f'<tr><th scope="row">{label}</th>')
        for arm in ARMS:
            counts = rows[4, arm].get("output", {}).get(key, (None, None, None))
            out.extend(f'<td class="{arm}">{display(value)}</td>' for value in counts)
        out.append('</tr>')
    out.append("""</tbody></table></div>
      <p>These totals count tool output before the controller truncates long results.
      Repeated reads count each time. The totals exclude the brief, test output and reading
      outside these commands. They cannot establish what either developer used.
      The API section reports token counts separately.</p>""")
    return "".join(out)


STRUCTURE = [
    ("In-code documentation", [("linked_files","Files naming a peer in notes"),
                               ("managed_links","Auto-managed navigation lines"),
                               ("managed_docs","Auto-managed summary lines"),
                               ("py_comments", "Python comments"), ("module_docs", "Module docstrings"),
                               ("function_docs", "Function docstrings"), ("class_docs", "Class docstrings"),
                               ("web_comments", "Web comment starts")]),
    ("File layout", [("prod", "Production files"), ("bytes", "Source bytes"), ("lines", "Nonblank lines"),
                     ("longest", "Longest line · characters"), ("largest", "Largest file · lines"),
                     ("share", "Largest file · byte share"), ("python_bytes", "Python bytes"),
                     ("web_bytes", "JS, HTML and CSS bytes")]),
    ("Python functions", [("functions", "Functions and methods"), ("function", "Longest function · lines"),
                          ("complexity", "Highest branch score"), ("duplicates", "Repeated bodies · copies")]),
    ("Local imports", [("imports", "Direct links"), ("cycles", "Cyclic groups")]),
]
WORK = [
    ("Before submission", [("first_edit", "To first save · min:sec"), ("early_reads", "Read commands before first save"),
                           ("first_unit", "First local test run")]),
    ("Change from prior phase", [("edited", "Files touched"), ("added", "Lines added"),
                                 ("removed", "Lines removed"), ("churn", "Added + removed")]),
    ("Elapsed · min:sec", [("initial", "To first submission"), ("elapsed", "To last submission"),
                           ("validated", "Through last API result")]),
    ("Recorded effort", [("finishes", "Submissions"), ("attempts", "API runs"),
                         ("validation", "API evaluation time")]),
]
TESTS = [
    ("Independent API checks", [("first", "First run · passed"), ("final", "Last run · passed"),
                                ("fixed", "Failed then passed"), ("regressed", "Passed then failed")]),
    ("Independent UI checks", [("first_browser", "First browser run · passed"),
                               ("browser", "Last browser run · passed"), ("desktop", "Desktop · passed"),
                               ("mobile", "Mobile · passed")]),
    ("Data continuity", [("first_upgrade", "First recorded upgrade from phase 1"),
                         ("upgrade", "Latest upgrade from phase 1")]),
    ("Developer tests", [("tests", "Test functions in ZIP"), ("runs", "Completed suite runs"),
                         ("unit", "Last recorded suite")]),
]
EXPERIMENTS = [
    ("Lifecycle", [("single_use_reset", "One-time password reset"),
                   ("restart_from_sqlite_snapshot", "Restart from SQLite copy")]),
    ("Boundary changes", [("control", "Original suite control"), *((name, name) for name in PROBES),
                          ("unverified", "Inconclusive variants")]),
]
ACTIVITY = [
    ("Manual requests", [("requests", "Consultations"), ("successful", "Successful commands")]),
    ("Automatic organization", [("organizations", "Regroupings applied"), ("moves", "File moves")]),
    ("Hook activity", [("edit_notes", "Edit responses"), ("stop_notes", "Finish responses"),
                       ("reviews", "Review prompts")]),
]


def review_window(home):
    """Compare two observed instants around B's first successful review request."""
    db, gate = home/"timeline.db", home/"A/.trial/go1"
    if not db.is_file() or not gate.is_file():
        return {}
    reviews = [r["time"] for r in load(home/"B/.trial/events.jsonl", lines=True)
               if r.get("phase") == 1 and r.get("event") == "consult" and
               r.get("name") == "review" and r.get("code") == 0 and number(r.get("time"))]
    if not reviews:
        return {}
    stamp = min(reviews) - float(gate.read_text())
    result = {}
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as con:
        end = con.execute("select min(t) from snapshots where arm='B' and t>?",(stamp,)).fetchone()[0]
        if not end:
            return {}
        for key,t in (("before",stamp),("after",end)):
            result[key] = clock(t)
            for arm in ARMS:
                row = con.execute("select data from snapshots where arm=? and t<=? order by t desc limit 1",
                                  (arm,t)).fetchone()
                if not row:
                    return {}
                result[key+arm] = inspect_tree(json.loads(zlib.decompress(row[0])))["complexity"]
    return result


def launch_skews(home):
    """Use the last paired release per phase, skipping aborted attempts and resumes."""
    result = {}
    for phase in PHASES:
        for path in sorted(home.glob(f"start-{phase}-start-*.json"), reverse=True):
            record = load(path)
            if (record.get("status") == "released" and record.get("phase") == phase
                    and record.get("mode") == "start" and number(record.get("skew_ms"))):
                result[phase] = record["skew_ms"]
                break
    return result


def confirmed_boundary_change(home):
    path = home / "boundary-effect.json"
    if not path.is_file():
        return False
    details = load(path)
    left, right = details.get("before", {}), details.get("after", {})
    return (left.get("original") == right.get("original") == "passed"
            and all(left.get(case) == "passed" and right.get(case) == "caught"
                    for case in ("Stock adjustment to zero", "Sale of final unit")))


def report(home):
    rows, warnings = collect(home)
    usage, usage_warnings = api_usage(home)
    warnings.extend(usage_warnings)
    metered = bool(usage or usage_warnings)
    usage_link = '<a href="#usage">API costs</a>' if metered else ""
    window = review_window(home)
    change = ""
    if window:
        change = (f'<h3 class="sub">First review request · phase 1</h3><p>At {window["before"]}, '
                  f'the peak Python branch scores were A {window["beforeA"]} and B {window["beforeB"]}. '
                  f'At the next saved B snapshot, {window["after"]}, the scores were '
                  f'A {window["afterA"]} and B {window["afterB"]}. These are snapshots on one clock. '
                  'The two agents may be at different stages of development.</p>')
    setup = load(home / "setup.json")
    paired = [n for n in PHASES if all("sizes" in rows[n, a] for a in ARMS)]
    latest = max(paired, default=None)
    baseline = setup.get("A") and setup.get("A") == setup.get("B")
    if setup.get("A") and setup.get("B") and not baseline:
        warnings.append("Initial Git trees differ between A and B.")
    expected = {"model": "gpt-6.1-terra", "reasoning": "xhigh", "version": REFERENCE_VERSION}
    if any(k in setup and setup[k] != v for k, v in expected.items()):
        warnings.append("Some setup fields differ from the planned model, reasoning level or Baliza version.")
    overview = (f"Phase {latest} · {PHASES[latest]}" if latest else "Awaiting a paired archive")
    cards = "".join(profile(rows.get((latest, a), {}), a) for a in ARMS)
    identical = ("The recorded starting Git trees matched before integration." if baseline
                 else "Matching starting Git trees could not be confirmed.")
    notices = ""
    if warnings:
        notices = '<aside><h3>Evidence notes</h3><ul>' + "".join(
            f"<li>{escape(note)}</li>" for note in warnings) + "</ul></aside>"
    samples = load(home / "sampling.json")
    if all(number(samples.get(k)) for k in ("frames","fps","gaps_over_2s","largest_gap_ms")):
        notices += ('<aside><h3>Recording coverage</h3><p>'
                    f'The recorder collected {samples["frames"]:,} frames with a target of {samples["fps"]} frames per second. '
                    f'There were {samples["gaps_over_2s"]} intervals longer than two seconds. '
                    f'The longest was {samples["largest_gap_ms"]/1000:.3f} seconds. '
                    'Both video speeds hold the last observed frame across gaps. Elapsed time comes from the event logs.</p></aside>')
    if (home / "Neutral-Prompt.md").is_file():
        notices += ('<aside><h3>Product-only brief</h3><p>The shared instructions specified the product, '
                    'runtime and interface contract. They left folder layout, comments and tests to each developer. '
                    'A submission required no prior unit run. Only B received the integrated startup guidance.</p></aside>')
    if skews := launch_skews(home):
        timings = " · ".join(f"Phase {phase} &nbsp; {ms:.6f} ms" for phase, ms in skews.items())
        notices += ('<aside><h3>Time between first requests</h3><p>' + timings +
                    '</p><p>The lab waited for both agents to finish setup and connect, then timed each '
                    'first generation request just before local dispatch. Network delays and server '
                    'scheduling can still differ.</p></aside>')
    if (home / "runner-update.json").is_file() and load(home/"runner-update.json").get("update")=="root-unittest":
        notices += ('<aside><h3>Test discovery during release 1</h3><p>The runner initially looked only under '
                    '<code>tests/</code>. Early run requests missed A’s root-level suite. The same discovery '
                    'fix went to both runners during release 1. The application files were untouched. '
                    'B also attempted commands outside the supported Baliza interface. These interactions '
                    'are included in time and usage. Independent checks used isolated copies.</p></aside>')
    if (home / "guard-observation.json").is_file() and load(home / "guard-observation.json").get("method")=="offline-static-counterfactual":
        notices += ('<aside><h3>A missed reminder</h3><p>In release 1 both suites missed the two stock defects. '
                    'In B, lines 262 and 285 of <code>pawline/api.py</code> called <code>fail()</code>, '
                    'which raised an exception. Baliza looked for a direct <code>raise</code> in each branch. '
                    'Replacing those two calls with equivalent direct raises in a separate in-memory analysis '
                    'produced one reminder covering both cases. The submissions stayed unchanged.</p></aside>')
    first_upgrade = load(home / "migration-4-first.json")
    if (first_upgrade.get("A", {}).get("reason") == "Phase 4 could not sign in with the original account."
            and first_upgrade.get("B", {}).get("pass") is True):
        notices += ('<aside><h3>Existing accounts after handoff</h3><p>At the first phase 4 upgrade, '
                    'A failed the access check for an account created in phase 1. B preserved the account and '
                    'passed the refund check. The controller returned the failed product requirement to A. '
                    'The data continuity rows show the initial and latest outcomes separately. '
                    'Neither agent had a command to retrieve earlier versions of overwritten files.</p></aside>')
    if (home / "probes-1-first.json").is_file():
        notices += ('<aside><h3>Test sensitivity check</h3><p>We updated the independent evaluator '
                    'to follow a computed balance and repeated the check on both frozen submissions. '
                    'Neither agent received the evaluator or its results. Application code stayed unchanged.</p></aside>')
    if confirmed_boundary_change(home):
        notices += ('<aside><h3>One reminder, two stock defects</h3><p>Immediately before and after '
                    'the phase 1 stock reminder, only B’s test file changed. Both suites passed on '
                    'the unchanged application. The earlier suite missed two separate defects that '
                    'prevented an adjustment to zero or a final-unit sale. Both broke the new test '
                    'with an application error. The lab requested another submission after a reminder. '
                    'This measures the integrated workflow, including the extra turn.</p></aside>')
    if (home / "visual-note.json").is_file() and load(home / "visual-note.json").get("issue") == "hero-crop":
        notices += ('<aside><h3>Visual observation</h3><p>In B’s first dashboard preview at 1360 × 850, '
                    'the banner cropped the dog’s face. The original square image showed both animals in full. '
                    'This observation concerns the early preview and carries no score.</p></aside>')
    if (home / "relay-note.json").is_file() and load(home / "relay-note.json").get("issue") == "unsupported-maintain-file":
        notices += ('<aside><h3>Tool availability</h3><p>During phase 1 the controller rejected '
                    'B’s <code>maintain --file app.py</code> query. Baliza’s map suggested the command, '
                    'but this interface did not support that option. B continued without the result. '
                    'The clock and usage totals include this attempt.</p></aside>')
    if (home / "relay-interruption.json").is_file():
        gap = load(home / "relay-interruption.json")
        waits = [gap["resume_requested_at"] - gap["paused_at"][a] for a in ARMS]
        notices += ('<aside><h3>Timing caveat</h3><p>During phase 1, the relay initially dropped two of B’s '
                    'file writes after a status sentence. Those complete blocks were restored from the responses '
                    'and checked against the original text. Both arms resumed from their own conversation. '
                    f'The clock includes {waits[0]:.1f} seconds paused for A and {waits[1]:.1f} for B, plus restart overhead. '
                    'Do not use elapsed time alone to rank these agents.</p></aside>')
    probes = ""
    if any(key in row for row in rows.values() for key in ("single_use_reset", "control", *PROBES)):
        probes = f"""<h3 class="sub">Additional experiments</h3>
        {matrix(rows, EXPERIMENTS, "Probe results")}
        <p>For each boundary, the fraction shows how many verified changes the developers’ tests
        caught. A separate request had to demonstrate a behavior change on a disposable copy and
        the original suite had to pass. Only variants with a clear caught or survived outcome enter
        the denominator. A failed assertion or a single unexpected application APIError in an
        executing test counts as detection. Missing sites and inconclusive runs give no evidence of detection.</p>"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Pawline · Baliza Lab comparison</title><style>{CSS}</style></head><body>
    <header><div class="wrap">
      <div class="mast"><div class="brand"><svg aria-hidden="true" viewBox="0 0 50 50">
      <path d="M4 42 21 7h11L15 42z" fill="#adb1ff"/><path d="m23 42 11-23 12 23H35l-1-4-2 4z" fill="#5ce1c2"/>
      </svg>Baliza <span>Lab</span></div><nav><a href="#structure">Structure</a><a href="#layout">Folders</a>
      <a href="#changes">Changes</a>{usage_link}
      <a href="#checks">Checks</a><a href="#feedback">Feedback</a></nav></div>
      <div class="intro"><div><div class="eyebrow">Comparative build study</div><h1>Pawline</h1>
      <p>Two AI developers follow the same four-phase brief for a veterinary application.
      In phase 4, a fresh developer takes over each codebase to add low-stock alerts.</p></div>
      <div class="config"><b>GPT-6.1 Terra</b><span>Extra high reasoning · Both arms{" · API" if metered else ""}</span>
      <span>{len(paired)} of 4 paired snapshots available</span></div></div>
      <div class="eyebrow">{overview} &nbsp; / &nbsp; Source concentration</div>
      <div class="cards">{cards}</div>
      <p class="hint">Each strip ranks files by byte size. The first segment marks the largest file.
      Files after the sixth share the final segment.</p>
    </div></header>
    <main class="wrap">
    <div class="legend"><span class="A"><em>A</em>{ARMS["A"]}</span>
    <span class="B"><em>B</em>{ARMS["B"]}</span><small>— &nbsp; Unavailable or inapplicable</small></div>
    {notices}
    <section id="structure"><div class="eyebrow">01 &nbsp; / &nbsp; Maintainability</div><h2>How the code is organized</h2>
      <p>Compare file sizes with the folder map below. For a change such as a reorder alert,
      look for where the stock rule lives, where the application saves data and which tests
      cover the feature. The longest line and byte share help identify compacted files.</p>
      {matrix(rows, STRUCTURE, "Frozen source")}
      <p>The Python tokenizer identifies comments and the syntax tree identifies docstrings.
      Web comments count when they begin a line, allowing indentation. Verified managed navigation
      lines and summaries have separate counts. File references count production files whose notes mention
      another existing production path. These counts exclude tests, generated maps and README
      files. A reference alone cannot show whether a note explains a design decision.</p>
      <p>A low import count can occur when most logic sits in one file. The analyzer only sees
      explicit Python imports and relative JavaScript references.</p>
    </section>
    {layout.build(home)}
    <section id="changes"><div class="eyebrow">02 &nbsp; / &nbsp; Delivery</div><h2>Change scope and timing</h2>
      <p>The fourth phase tests handoff. Compare how many production files changed and how long
      each new developer took to submit the stock alerts.</p>
      {timelines(rows, setup)}
      {matrix(rows, WORK, "Work by phase")}
      <p>The work table counts all production edits, including updates to managed comments.
      The folder comparison lists verified changes to those notes separately. A move counts as
      a removal and an addition in both views.</p>
      <p>Both submission clocks start at the first recorded start in that phase. The last submission
      includes fixes, repeated tests and any waiting between attempts. The last API result also
      includes waiting for the evaluator, which checks the two arms in sequence. API evaluation time
      sums the recorded run durations and can overlap the clock above. Separate UI and migration
      checks have no duration in these logs.</p>
      {handoff(rows)}
    </section>
    {usage_table(usage) if metered else ""}
    <section id="checks"><div class="eyebrow">03 &nbsp; / &nbsp; Behavior</div><h2>What the checks verified</h2>
      <p>Each application API run includes the requirements from preceding phases. With one evaluation,
      the first and last results refer to the same run. A first browser score requires a separate
      first-run record. The saved browser checks cover
      demo sign-in, layout, desktop navigation and runtime errors.</p>
      {matrix(rows, TESTS, "Validation")}
      <p>Changes in API outcomes compare matching check names on the first and last attempts.
      The upgrade test carries one clinic database through the release sequence and checks a refund.
      The developer suite comes from each project. Its size alone cannot establish coverage.</p>
      {probes}
    </section>
    <section id="feedback"><div class="eyebrow">04 &nbsp; / &nbsp; Process</div><h2>Recorded Baliza activity</h2>
      <p>Manual consultations use the trial command relay. Automatic moves count each file moved
      during a verified regrouping, including repeat moves. Hook counts include only nonempty
      responses at edit and finish checkpoints. A response can contain several suggestions.
      The logs establish delivery but cannot show which suggestion influenced a decision.</p>
      {matrix(rows, ACTIVITY, "Event log")}
      {consultations(rows)}
      {change}
    </section>
    <section class="method"><h2>Reading the evidence</h2><div>
      <p><b>Scope.</b> {identical} This is a single paired exercise. Developer choices, execution order
      and tooling can all affect the results. The comparison cannot isolate a causal effect.</p>
      <p><b>Source.</b> Measures use archived Python, JavaScript, HTML and CSS outside conventional
      test and documentation paths. Bytes use original files. Nonblank lines include comments.
      The longest line counts Unicode characters without its line ending.</p>
      <p><b>Folders and responsibilities.</b> The file map groups paths by their immediate
      directory, preserving subfolders. Compare the Python labels with files touched in each
      transition. Shared labels suggest places to inspect. Folder depth and file count alone
      cannot establish whether the design is easy to change.</p>
      <p><b>Function size.</b> Python spans run from the definition through its last statement,
      including intervening blank lines. The branch estimate starts at one and adds conditionals,
      loops, handlers, match cases, boolean joins and comprehension decisions.</p>
      <p><b>Similarity.</b> Duplicate counts include excess copies of Python bodies with at least
      three statements, preserving names and literal values. A cycle counts one strongly connected
      group, including a self-import.</p>
      <p><b>Change size.</b> Consecutive phase ZIPs are compared by relative file path and physical
      lines. Added and deleted files count. A replaced line is one removal plus one addition.
      Line ending differences alone have no effect.</p>
      <p><b>Sources of evidence.</b> Phase archives, setup metadata, trial events, checkpoint
      verdicts, browser reports, migration results and optional probes. The report includes
      relative file paths and measurements. It omits source text and raw logs. A dash marks
      missing or inapplicable evidence.</p>
    </div></section>
    <footer>Baliza Lab &nbsp; / &nbsp; Pawline &nbsp; · &nbsp; Local study</footer></main></body></html>"""


CSS = """
*{box-sizing:border-box}
:root{--ink:#142238;--body:#465972;--edge:#d8e1eb;--page:#f5f7fb;--navy:#0e192a;--mono:Consolas,monospace}
.A{--color:#5348a8;--bright:#b9b3ff;--tint:#f5f4ff}
.B{--color:#096555;--bright:#62e1c3;--tint:#edfaf6}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 'Segoe UI',Arial,sans-serif;
  font-variant-numeric:tabular-nums;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.wrap{width:min(1160px,92%);margin-inline:auto}
header{background:radial-gradient(ellipse at 0% 0%,#232d49,transparent 55%),
  radial-gradient(ellipse at 105% 100%,#12413f,transparent 50%),var(--navy);color:#fff;padding-bottom:30px}
.mast,.brand,nav,.intro,.cards,.profile h2,.big,.smallrow,.facts,.legend,.legend span,.lane,.commands{
  display:flex;align-items:center}
.mast,.intro,.smallrow{justify-content:space-between}
.mast{height:82px;border-bottom:1px solid #ffffff2b}
.brand{font-size:23px;font-weight:700;letter-spacing:-.8px;gap:8px}
.brand span{font-weight:400;color:#b3c0d9}.brand svg{width:37px}
nav{gap:30px}nav a{color:#cdd8e9;text-decoration:none;font-size:14px}nav a:hover{text-decoration:underline}
.intro{padding:50px 0;gap:24px}
h1,h2,h3,p{margin:0}
h1,h2,h3{line-height:1.14;letter-spacing:-.04em;font-weight:650}
h1{font-size:clamp(52px,6vw,84px);margin:8px 0 14px}
h2{font-size:clamp(28px,3vw,39px);margin:10px 0 15px}
h3{font-size:21px;letter-spacing:-.02em}
p{color:var(--body);max-width:92ch}header p{color:#c4d0e4;max-width:63ch;font-size:17px}
.eyebrow,.band th,footer{font:600 13px var(--mono);text-transform:uppercase;letter-spacing:1.5px;color:#546688}
header .eyebrow{color:#acc1e2}
.config{display:grid;gap:6px;padding:8px 0 8px 28px;border-left:2px solid #64d5ba;
  color:#bccce3;font-size:15px;flex-shrink:0}.config b{font-size:24px;color:white}
.cards{gap:20px;margin:16px 0}
.profile{background:#ffffff08;box-shadow:inset 0 0 0 1px #ffffff24;border-radius:18px;flex:1;
  min-width:0;padding:26px}
.profile h2{margin:0;gap:13px;font-size:22px;letter-spacing:-.02em}
em{font:700 15px var(--mono);display:inline-grid;place-items:center;width:29px;height:29px;
  border-radius:8px;background:var(--bright);color:var(--navy)}
.big{gap:20px;margin:26px 0 20px}
.big strong{font-size:clamp(40px,4vw,57px);line-height:1;letter-spacing:-.04em;color:var(--bright)}
.big span{line-height:1.4;color:#ced8e7;font-size:15px}
.strip{display:flex;height:18px;border-radius:5px;overflow:hidden;background:#ffffff13}
.strip i{background:var(--bright);opacity:.46;border-left:2px solid var(--navy)}
.strip i:first-child{border:none;opacity:1}
.smallrow{color:#c6d3e9;font:14px var(--mono);gap:12px;margin-top:11px}
.facts{justify-content:space-between;gap:12px;padding-top:20px;margin-top:22px;border-top:1px solid #ffffff21}
.facts b,.facts span{display:block}.facts b{font-size:26px}.facts span{font-size:14px;color:#c6d3e9}
.hint{font-size:14px;max-width:none;color:#aebfd8}
.legend{gap:26px;position:sticky;top:0;z-index:2;background:var(--page);min-height:72px;
  border-bottom:1px solid var(--edge);font-weight:650;font-size:15px}
.legend span{gap:9px}.legend small{margin-left:auto;font-weight:400;font-size:14px;color:var(--body)}
section{padding:48px 0;border-bottom:1px solid var(--edge);scroll-margin-top:60px}
.sheet{margin:24px 0 15px;background:white;border-radius:15px;overflow:auto;border:1px solid var(--edge)}
.sheet:focus-visible{outline:3px solid #8796ed}
#usage table{min-width:1130px}
#usage thead th:first-child{width:14%}#usage thead th:nth-child(2){width:9%}
#usage tr>th:first-child{white-space:nowrap}
#usage em{margin-right:6px}
#usage td{color:var(--ink);font-weight:600}
#usage td small{display:block;font:13px/1.7 var(--mono);white-space:nowrap;color:var(--body)}
#usage tbody:first-of-type tr>*{background:var(--tint)}
#usage td:last-child,#usage td:last-child small{color:var(--color);font-weight:700}
#usage p+p{margin-top:14px}
#usage .combined{font-size:18px;color:var(--ink)}
#usage .combined b{margin-left:10px}
table{border-collapse:separate;border-spacing:0;table-layout:fixed;width:100%;min-width:880px;font-size:15px}
th,td{padding:10px 4px;text-align:center;line-height:1.33;border-bottom:1px solid #e6ecf2}
th{font-weight:500}tr>th:first-child:not(.A){text-align:left;padding-left:18px}
thead tr:first-child th{background:var(--navy);color:#f2f6ff;font-size:15px;font-weight:600;padding-block:15px}
thead tr:first-child th:first-child{width:23%}thead small{color:#aebfd8;margin-right:10px;font:14px var(--mono)}
thead tr:last-child th{font:700 15px var(--mono);padding:7px 0;background:var(--tint);color:var(--color)}
tbody th{background:#fff}
td.A,td.B{font-weight:600;color:var(--color)}td.A,th.A{border-left:1px solid var(--edge)}
tr:nth-child(odd) td.A,tr:nth-child(odd) td.B{background:var(--tint)}
td.missing{color:#9eacbd;font-weight:400}
.band th,.band td{background:#eaf0f7;padding-block:10px}
.band th{font-size:12px;letter-spacing:.6px}
tbody tr:not(.band):hover>*{background:#e4ebf8}tbody:last-child tr:last-child>*{border-bottom:0}
.timebox{border:1px solid var(--edge);border-radius:15px;margin:23px 0 12px;background:#fff;padding:25px}
.timebox h3{margin-bottom:23px}.timebox p{font-size:14px}
.lane{gap:18px;margin-block:15px}.lane b{width:70px;text-align:right;font:600 18px var(--mono)}
.lane div{flex:1;display:flex;background:#eef2f7;height:25px;border-radius:5px;overflow:hidden}
.lane span{background:var(--color);border-right:2px solid white}
.lane span:nth-child(even){opacity:.65}
.commands{gap:10px;margin-top:16px;flex-wrap:wrap}
.commands span{font:15px var(--mono);color:var(--color);padding:6px 10px;border-radius:6px;
  background:var(--tint);border:1px solid var(--edge)}
.sub{margin-top:34px}
.method>div{display:grid;grid-template-columns:repeat(2,1fr);gap:20px 40px}
.method h2{font-size:29px;margin-bottom:24px}.method p{font-size:15px}.method b{color:var(--ink)}
aside{margin-top:26px;padding:18px 24px;background:#fff4da;border-left:4px solid #e4a750;color:#684c16}
aside ul{margin-bottom:0}
footer{padding:30px 0 50px}
@media(max-width:920px){
  .legend small::after{content:" · Scroll tables sideways"}
  .intro{padding:32px 0}.profile{padding:18px}.facts span{font-size:12px}.smallrow{font-size:12px}
  tr>th:first-child:not(.A){position:sticky;left:0;z-index:1;box-shadow:2px 0 4px #24375a13}
}
@media(max-width:740px){
  .mast{height:auto;padding:15px 0;flex-wrap:wrap;gap:12px}nav{gap:16px;flex-wrap:wrap}
  .intro,.cards{align-items:stretch;flex-direction:column}.config{padding:3px 14px;gap:1px}
  .config b{font-size:19px}.cards{gap:12px}.big{margin:16px 0}.profile h2{font-size:19px}
  .facts{margin-top:13px;padding-top:10px;align-items:flex-start}.facts b{font-size:22px}.smallrow{flex-wrap:wrap;gap:4px}
  .legend{gap:8px 15px;font-size:13px;flex-wrap:wrap;padding-block:12px}
  .legend small{margin:0;font-size:12px;width:100%}.legend em{width:23px;height:23px}
  table{min-width:790px;font-size:13px}thead tr:first-child th:first-child{width:19%}
  thead tr:first-child th{font-size:13px}tr>th:first-child:not(.A){padding-inline:9px}
  .timebox{padding:17px}.lane{gap:9px}.method>div{grid-template-columns:1fr}
  section{scroll-margin-top:77px;padding:34px 0}.sheet{border-radius:9px}
}
@media print{
  #usage table{min-width:0}#usage td small{font-size:10px}
  @page{size:A4 landscape;margin:12mm}
  .wrap{width:100%}.legend{position:static}section{padding:20px 0}header,section{break-before:page}
  .mast{height:55px}nav{display:none}.intro{padding:24px 0}table{min-width:0;font-size:12px}
  th,td{padding-block:5px}.sheet{overflow:visible}.band th{font-size:10px}
  tr,.timebox,.profile{break-inside:avoid}h2,h3{break-after:avoid}
}
"""


def main():
    output = HOME / "Pawline-Report.html"
    if output.resolve() != output or (output.exists() and output.stat().st_nlink > 1):
        raise ValueError("Refusing a linked report destination")
    output.write_text(report(HOME), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
