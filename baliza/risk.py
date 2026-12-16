"""Explainable review priorities. Only explicit queries ask for local history."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from heapq import nsmallest
import ast
import os
import re
import stat
import subprocess
from tempfile import TemporaryFile

from . import evidence, relations, source_links
from .portable import _TEST


def _history(root, paths):
    """Sample recent first-parent commits in one bounded, local, name-only query."""
    try:
        marker = (root / ".git").lstat()
        if not stat.S_ISDIR(marker.st_mode) or getattr(marker, "st_reparse_tag", 0):
            return None
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
        argv = ["git", "--no-pager", "--no-replace-objects", "--git-dir=.git", "--work-tree=.",
                "log", "--max-count=50", "--first-parent", "--format=%x00%H", "--name-only",
                "--no-decorate", "--no-color", "--no-renames", "--no-ext-diff", "--no-textconv",
                "--no-notes", "--no-show-signature", "-z", "HEAD", "--"]
        with TemporaryFile() as output:
            proc = subprocess.run(argv, cwd=root, env=env, stdout=output, stderr=subprocess.DEVNULL,
                                  stdin=subprocess.DEVNULL, timeout=2)
            if proc.returncode or not 0 < output.tell() <= 4 * 1024 * 1024:
                return None
            output.seek(0)
            raw = output.read()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not raw.endswith(b"\0"):
        return None
    # Empty NUL-delimited fields precede commit hashes. Git adds one newline
    # before the first name. Preserve all other whitespace in source paths.
    fields = iter(raw[:-1].split(b"\0"))
    counts, commits = Counter(), []
    for field in fields:
        if not field:
            oid = next(fields, b"")
            if not re.fullmatch(rb"[a-f0-9]{40}(?:[a-f0-9]{24})?", oid):
                return None
            commits.append(oid.decode("ascii"))
            first = True
        elif not commits:
            return None
        else:
            name = os.fsdecode(field.removeprefix(b"\n") if first else field)
            first = False
            if name in paths:
                counts[name] += 1
    if not commits:
        return None
    return {p: dict(changes=counts[p], sample=len(commits), head=commits[0][:12]) for p in paths}


def _lines(report, path, span):
    if path not in report:
        return None
    hits, misses = report[path]
    executed, missing, index = len(hits), len(misses), 0
    if span:
        start, end = span
        executed = bisect_right(hits, end) - bisect_left(hits, start)
        index = bisect_left(misses, start)
        missing = bisect_right(misses, end) - index
    if not executed and not missing:
        return None
    return dict(source="coverage.json", executed=executed, missing=missing,
                first_missing=misses[index] if missing else None)


def _handlers(project, path):
    """Associate decorator lines with their Python functions, once per routed file."""
    if not path.endswith(".py"):
        return {}
    try:
        tree = ast.parse(project.files[path])
    except (SyntaxError, ValueError, RecursionError):
        return {}
    return {deco.lineno: (fn.name, fn.lineno) for fn in ast.walk(tree)
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for deco in fn.decorator_list}


def _links(project, paths):
    """Keep symbol calls separate from file imports and from references in tests."""
    if not hasattr(project, "_source_links"):
        project._source_links = source_links.graph(project)
    by_file = project._source_links
    links = defaultdict(lambda: (set(), set()))
    for path in paths:
        links[path, None, None] = (set(by_file[path]["used_by"]), set(by_file[path]["tests"]))
        for ref in project.incoming.get(path, ()):
            caller = ref["path"]
            if caller == path:
                continue
            group = 1 if _TEST.search(caller) else 0
            links[path, None, None][group].add(caller)
            links[path, ref["target"], ref["target_line"]][group].add(caller)
    handlers = {}
    for ref in relations.edges(project):
        path, caller = ref["target"], ref["source"]
        if (ref["confidence"] != "high" or path not in paths or caller == path
                or ref["kind"] not in {"http", "process"}):
            continue
        group = 1 if _TEST.search(caller) else 0
        links[path, None, None][group].add(caller)
        if ref["kind"] == "http":
            if path not in handlers:
                handlers[path] = _handlers(project, path)
            if handler := handlers[path].get(ref["target_line"]):
                links[path, *handler][group].add(caller)
    return links, by_file


def rank(project, findings, *, focus=(), limit=3):
    """Rank before truncating. Points compare priorities, never probabilities of failure."""
    if limit < 1:
        raise ValueError("the limit must be positive")
    rows = [r for r in findings if r["path"] in project.records]
    if not rows:
        return []
    focus = {focus} if isinstance(focus, str) else set(focus)
    paths = {r["path"] for r in rows}
    history = _history(project.root, paths) or {}
    report = evidence.line_coverage(project)
    links, by_file = _links(project, paths)
    ranges = {(p, fn["name"], fn["line"]): fn["end"] for p in report.keys() & paths
              for fn in project.records[p].get("structure", ())}

    def priority(row):
        path, line = row["path"], row["line"]
        metrics = row.get("metrics", {})
        name = metrics.get("name")
        key = (path, name, line) if name else (path, None, None)
        users, tests = links[key]
        imports = by_file[path]["imports"]
        span = (line, ranges.get(key, line)) if name else None
        measured = _lines(report, path, span)
        recent = history.get(path)
        complexity, depth = metrics.get("complexity"), metrics.get("depth")
        score, reasons, relevance = 0, [], None
        if path in focus:
            relevance, score = "direct", 120
        elif any(r["path"] in focus for r in row.get("related", ())):
            relevance, score = "related", 60
        elif focus and (not users.isdisjoint(focus) or not focus.isdisjoint(imports)):
            relevance, score = "neighbor", 30
        if relevance:
            reasons.append(f"{relevance} focus match")
        if row.get("confidence") == "high":
            score += 8
            reasons.append("high confidence")
        if complexity is not None:
            score += min(30, complexity) + min(8, 2 * (depth or 0))
            reasons.append(f"complexity {complexity}, depth {depth}")
        if users:
            score += min(24, 4 * len(users))
            reasons.append(f"{len(users)} consumer file{'s' if len(users) != 1 else ''}")
        if imports:
            score += min(6, len(imports))
            reasons.append(f"{len(imports)} file import{'s' if len(imports) != 1 else ''}")
        if recent and recent["changes"] > 1:
            score += min(18, (recent["changes"] - 1) * 3)
            reasons.append(f"file changed in {recent['changes']}/{recent['sample']} recent commits")
        if measured:
            missed = measured["missing"]
            total = missed + measured["executed"]
            score += (15 * missed + total - 1) // total
            reasons.append(f"{missed}/{total} reported lines missed")
        elif not tests and not project.skipped and not _TEST.search(path):
            score += 4
            reasons.append("no direct test link found")
        signals = dict(scope="symbol" if name else "file", focus=relevance,
                       complexity=complexity, depth=depth, history=recent,
                       consumers=len(users), file_imports=len(imports), test_links=len(tests),
                       coverage=measured)
        if name:
            file_users, file_tests = links[path, None, None]
            signals["file_consumers"] = len(file_users)
            signals["file_tests"] = len(file_tests)
        if users:
            signals["consumer_example"] = min(users)
        if tests:
            signals["test_example"] = min(tests)
        result = dict(row, score=score, reasons=reasons, evidence=signals)
        if name:
            result["name"] = name
        return result

    return nsmallest(limit, map(priority, rows), key=lambda item: (
        -item["score"], item["path"], item["line"], item["rule"], item.get("key", "")))
