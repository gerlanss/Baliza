"""Structural review based on local evidence. Findings here never block work."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath

from . import flow, organization, placement, responsibilities, structure
from .git_scope import before_bounded, git
from .languages import LANGUAGES
from .portable import Project, _IGNORED


def _id(*parts):
    return sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def audit(project):
    if not hasattr(project, "_review"):
        rows = [*organization.audit(project), *responsibilities.audit(project),
                *flow.audit(project), *structure.audit(project), *placement.audit(project)]
        project._review = sorted(rows, key=lambda r: (
            r["confidence"] != "high", "metrics" in r, r["path"], r["line"], r["rule"], r["key"]))
    return project._review


def intersects(row, selected):
    return row["path"] in selected or any(p["path"] in selected for p in row["related"])


def focused(project, path, target, *, full=False):
    """Include copies of the rule even without a call connecting them to the symbol."""
    for row in audit(project):
        if not full and row["confidence"] != "high":
            continue
        for ref in [row, *row["related"]]:
            if ref["path"] == path and (target is None or target["line"] <= ref["line"] <= target["end"]):
                yield row
                break


def _input(path):
    p = PurePosixPath(path)
    return (p.suffix.lower() in LANGUAGES or p.suffix == ".sema" or path in {"tsconfig.json", "jsconfig.json"}) and not (
        _IGNORED.intersection(p.parts) or p.name.startswith(".env") or p.name.endswith((".min.js", ".min.css")))


def _eol(path, old, current, changes):
    """Warn only when Git itself records an almost complete rewrite."""
    a, b = old.count("\n"), current.count("\n")
    if (min(a, b) < 24 or changes[0] < .9*b or changes[1] < .9*a or
            (old.count("\r\n"), current.count("\r\n")) not in ((a, 0), (0, b))):
        return None
    # Blank lines and isolated delimiters do not establish a rewrite.
    left, right = (Counter(s for s in text.splitlines() if len(s.strip()) >= 4)
                   for text in (old, current))
    matches = left & right
    # Compare the shared fraction of both versions, even when the file grew.
    if len(matches) < 12 or 2 * sum(matches.values()) < .7 * (sum(left.values()) + sum(right.values())):
        return None
    prior = "CRLF" if "\r\n" in old else "LF"
    return dict(path=path, line=1, rule="finais_de_linha", confidence="high", related=[],
                key=_id(path, prior), note=f"Git shows nearly the whole file changed. Preserve {prior} when writing.")


def baseline(project, paths, ref, *, only_eol=False):
    """Reconstruct the previous tree once, including deletions and new sources."""
    selected = {p for p in paths if p in project.files and _input(p)}
    stats = {}
    raw_stats = git(project.root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                    "--numstat", "-z", ref, "--", optional=True)
    if raw_stats is None:
        return [], False
    for raw in raw_stats.split(b"\0"):
        if not raw:
            continue
        added, removed, name = raw.split(b"\t", 2)
        path = os.fsdecode(name)
        if _input(path):
            stats[path] = (int(added), int(removed)) if added.isdigit() and removed.isdigit() else (0, 0)
    # Project the baseline without new sources, including untracked files.
    if len(stats) > 256 or project.skipped:
        return [], False
    if only_eol:
        # Extensive diffs are enough to check only line-ending conversions.
        stats = {p: delta for p, delta in stats.items() if p in selected and min(delta) >= 21}
        if not stats:
            return [], None
    files = project.files.copy()
    for path in selected - stats.keys():
        files.pop(path, None)
    eol = []
    originals = before_bounded(project.root, ref, stats)
    if originals is None:
        return [], False
    for path, data in originals.items():
        if data is None:
            files.pop(path, None)
            continue
        if b"\x00" in data:
            return [], False
        try:
            old = data.decode("utf-8-sig")
        except UnicodeError:
            return [], False
        files[path] = old
        if path in selected:
            item = _eol(path, old, project.files[path], stats[path])
            if item:
                eol.append(item)
    if only_eol:
        return eol, None
    previous = None
    if any(PurePosixPath(p).suffix.lower() in LANGUAGES for p in files):
        previous = Project(project.root, snapshot=(files, []), reuse=project, historical=True)
    return eol, previous


def changed(project, paths, ref, *, editing=False):
    selected = set(paths) & project.records.keys()
    if not selected:
        return [], False
    current = [r for r in audit(project) if intersects(r, selected)
               and (not editing or r["confidence"] == "high")]
    eol, previous = baseline(project, paths, ref, only_eol=not current)
    if previous is False:
        return [], True
    prior = {r["key"]:r for r in audit(previous)} if current and previous else {}
    def worse(r):
        old = prior.get(r["key"])
        if not old:
            return True
        if r["confidence"] == "high" and old["confidence"] != "high":
            return True
        return any(v>old.get("metrics",{}).get(k,0) for k,v in r.get("metrics",{}).items() if type(v) is int)
    new = [r for r in current if worse(r)]
    if editing and ref:
        new = structure.dispatch_hint(project, previous, new)
    # Preserve the visible semantic fix even when the write also changed CRLF.
    return sorted(new + eol, key=lambda r: (r["confidence"]!="high", r["rule"]=="finais_de_linha")), False


def hints(items):
    from .placement import language
    from .project_map import _finding_note
    lang = language()
    for row in items:
        if row["confidence"] != "high":
            continue
        prefix = "Line" if lang == "en" else "Linha"
        yield dict(row, severity="aviso", category="organization",
                   note=f"{prefix} {row['line']}: {_finding_note(row, lang)}")


def project_hint(root, paths, ref):
    """The optional review does not replace the Python contract verifier."""
    from .preference import state
    if not paths or not ref:
        return []
    try:
        if state(root)["status"] != "yes":
            return []
        project = Project(root, persist=True)
        rows, _ = changed(project, paths, ref, editing=True)
        return list(hints(rows))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return []


def report(project, args):
    """Deliberately short output. Per-file details are available through explain."""
    from .portable_cli import _changes
    from .risk import rank
    from .project_map import _finding_note
    if args.limit < 1:
        raise ValueError("the limit must be positive")
    if args.file and args.file not in project.records:
        raise ValueError("file is outside the index")
    revision, partial = None, False
    if args.changed:
        selected, revision = _changes(project, args.base)
        rows, partial = changed(project, selected, revision)
    else:
        rows = audit(project)
    if args.file:
        rows = [r for r in rows if intersects(r, {args.file})]
    # Keep cached facts and the hook's dismissal keys independent of changing
    # history and test evidence. Only prioritize the explicit review response.
    focus = {args.file} if args.file else selected if args.changed else ()
    result = dict(scope="new" if args.changed else "project", partial=partial or bool(project.skipped),
                  files=len(project.records), total=len(rows), by_rule=dict(Counter(r["rule"] for r in rows)),
                  findings=rank(project, rows, focus=focus, limit=args.limit))
    result["findings"] = [dict(row, note=_finding_note(row, "en")) for row in result["findings"]]
    if revision:
        result["base"] = revision
    if args.file:
        result.update(path=args.file, responsibility=responsibilities.describe(project, args.file, language="en"),
                      sources=list(flow.sources(project, audit(project), path=args.file))[:args.limit])
    from .maintenance import collect, integrated
    if args.file or args.changed and integrated(project):
        selection = {args.file} if args.file else selected
        for important, row in collect(project, selection, language="en"):
            if args.file or important and "key" in row:
                result["maintenance"] = row
                break
    if args.format == "text":
        print(f"{result['total']} review findings · {result['files']} sources · static analysis")
        if result["partial"]:
            print("Partial read. Query the full diagnosis with scan and review.")
        if args.file:
            print(result["responsibility"]["summary"])
        if "maintenance" in result:
            file = result["maintenance"]["path"]
            print(f"Maintenance · maintain --file {file}")
        for row in result["findings"]:
            print(f"{row['path']}:{row['line']} · {row['note']}")
            why = " · ".join(row["reasons"][:3])
            if why:
                print(f"  Priority {row['score']} · {why}")
    else:
        print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 0
