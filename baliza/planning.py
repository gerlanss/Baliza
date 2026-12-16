"""On-demand task planning over local, inspectable facts. No model or network."""
from collections import defaultdict
import io
import json
import re
import tokenize
from types import SimpleNamespace
import unicodedata

from . import advice, assumptions, decisions, relations, review, risk, scenarios, source_links
from .portable import Project, _TEST
from .languages import _tokens

# Generic task words carry little evidence. Agents can supply code identifiers
# for other languages or new concepts that have no lexical match yet.
_STOP = frozenset("""
    the for that from with have about this and how should what where which when can are
    want need change implement support create new add check multiple into use using more
    para uma quais qual quero alterar como por onde das dos com que nos nas criar nova
    novo implementar adicionar mais varios varias multiplas multiplos preciso existe
    los las con una quiero cambiar mas implementar donde como
    need would like require required does could might modify existing have only want
    affected assume assumptions system parts tests contracts need
    quais precisam pressupõem partes pressupoe sistema assume existem apenas testes contratos
    const def return import class function async export true false null
""".split())
_WORD = re.compile(r"[^\W\d_][^\W_]*")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_MAX_FOCUS = 24


def _words(text):
    split = _CAMEL.sub(" ", text)
    clean = "".join(c for c in unicodedata.normalize("NFKD", split.casefold())
                    if not unicodedata.combining(c))
    for word in _WORD.findall(clean):
        if 3 <= len(word) <= 64 and word not in _STOP:
            yield word
            if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
                yield word[:-1]


def _identifiers(text, language):
    if language == "Python":
        try:
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type == tokenize.NAME:
                    yield token.string, token.start[0]
        except (tokenize.TokenError, SyntaxError):
            return
    elif language not in {"HTML", "CSS"}:
        for word, line in _tokens(text, language, 1):
            if word.isidentifier():
                yield word, line


def _matches(project, terms, records, edges):
    """Score matches only on known paths, symbols, routes and identifiers."""
    hits = {}
    def hit(path, line, label, value, weight):
        common = terms.intersection(_words(value))
        if not common or _TEST.search(path) or path not in project.records:
            return
        score = weight + min(3, len(common))
        if path not in hits or score > hits[path][0]:
            hits[path] = score, dict(path=path, line=line, via=label, terms=sorted(common)[:3])
    for path, record in project.records.items():
        hit(path, 1, "path", path.rsplit(".", 1)[0], 4)
        for fn in record["symbols"]:
            hit(path, fn["line"], "symbol", fn["name"], 7)
        for route in record["routes"]:
            hit(path, route["line"], "route", route["route"], 6)
        if path not in hits and not _TEST.search(path):
            text = project.files[path]
            folded = text.casefold()
            if text.isascii() and not any(term in folded for term in terms):
                continue
            for name, line in _identifiers(text, project.language(path)):
                hit(path, line, "identifier", name, 1)
                if path in hits:
                    break
    for row in records:
        for path in row["files"]:
            hit(path, 1, "decision", row["title"] + " " + row["why"], 5)
    for edge in edges:
        hit(edge["source"], edge["line"], edge["kind"], edge["name"], 5)
    return [r for _, r in sorted(hits.values(), key=lambda item: (-item[0], item[1]["path"]))]


def _neighbors(project, paths, edges):
    """Follow two local hops. Do not fan out through tests or uncertain edges."""
    if not hasattr(project, "_source_links"):
        project._source_links = source_links.graph(project)
    links = project._source_links
    nearby = defaultdict(list)
    tasks, implementations = defaultdict(set), defaultdict(list)
    for edge in edges:
        if edge["confidence"] != "high":
            continue
        if edge["kind"] == "contract":
            key = (edge["target"], edge["name"])
            tasks[edge["source"]].add(key)
            implementations[key].append((edge["source"], edge["line"], "contract"))
            continue
        nearby[edge["source"]].append((edge["target"], edge["target_line"], edge["kind"]))
        nearby[edge["target"]].append((edge["source"], edge["line"], edge["kind"]))
    seen, tests = set(paths), {}
    queue = [(p, 0) for p in paths]
    for path, depth in queue:
        neighbors = list(nearby[path])
        for task in sorted(tasks[path]):
            neighbors.extend(implementations[task])
        for row in project.incoming.get(path, ()):
            neighbors.append((row["path"], row["line"], "caller"))
        for row in project.outgoing.get(path, ()):
            neighbors.append((row["path"], row["line"], "call"))
        for kind in ("tests", "used_by", "imports"):
            neighbors.extend((p, 1, kind) for p in links[path][kind])
        for other, line, kind in neighbors:
            if other not in project.records:
                continue
            if _TEST.search(other):
                tests.setdefault(other, dict(path=other, line=line, via=path, kind=kind))
            elif depth < 2 and other not in seen and len(paths) < _MAX_FOCUS:
                paths.append(other)
                seen.add(other)
                queue.append((other, depth + 1))
    return list(tests.values())


def _contracts(project, paths, edges):
    for path in paths:
        for item in project.records[path]["routes"]:
            yield dict(path=path, line=item["line"], kind="route",
                       name=item["method"] + " " + item["route"])
    seen = set()
    for row in edges:
        if row["kind"] not in ("contract", "database"):
            continue
        key = row["target"], row["target_line"], row["kind"], row["name"]
        if key not in seen:
            seen.add(key)
            yield dict(path=key[0], line=key[1], kind=key[2], name=key[3])


def _gaps(project, paths):
    for row in advice.groups(project, paths):
        if row["path"] in paths:
            for case in row["scenarios"]:
                if case["status"] == "missing":
                    name = advice._STOCK_LABELS.get(case["name"], case["name"])
                    yield dict(path=row["path"], line=row["line"], name=row["name"],
                               scenario=name, status="no_matching_example")
    if not project.skipped:
        for row in scenarios.untested(project, paths):
            yield dict(row, status="no_direct_test_identified")


def _priority(row):
    return {k:row[k] for k in ("path", "line", "name", "rule", "score", "reasons", "evidence") if k in row}


def _steps(priorities, hypotheses, contracts, tests, gaps, decisions):
    """Order checks before refactoring and keep the original evidence location."""
    def step(action, row):
        return dict(action=action, path=row["path"], line=row["line"])
    if decisions:
        yield step("Confirm the recorded rationale still applies", decisions[0])
    if contracts:
        yield step("Check the contract and callers before editing", contracts[0])
    if gaps:
        yield step("Characterize the unverified behavior", gaps[0])
    elif hypotheses:
        yield step("Check the assumption against a counterexample", hypotheses[0])
    if priorities:
        yield step("Review the highest priority change in isolation", priorities[0])
    if tests:
        yield step("Run the related checks and verify the changed behavior", tests[0])


def plan(project, task="", *, files=(), terms=(), scope=None, limit=3):
    """Task mode never fills an empty search with unrelated project debt."""
    if not 1 <= limit <= 20:
        raise ValueError("provide a limit between 1 and 20")
    if len(task) > 1024 or len(terms) > 16 or any(len(t)>100 for t in terms):
        raise ValueError("use a brief task and up to 16 source terms")
    if scope is not None and not re.fullmatch(r"[^\W\d]\w{0,63}", scope):
        raise ValueError("use a single scope identifier")
    if len(files) > 12 or not set(files) <= project.records.keys():
        raise ValueError("anchor the task to at most 12 indexed sources")
    maintenance = not (task.strip() or terms or files or scope)
    records, partial = decisions.records(project)
    records = [r for r in records if r["status"] != "superseded"]
    links = relations.edges(project)
    anchors = [dict(path=p, line=1, via="explicit") for p in dict.fromkeys(files)]
    if maintenance:
        prioritized = risk.rank(project, review.audit(project), limit=limit)
        anchors = [dict(path=r["path"], line=r["line"], via="priority") for r in prioritized]
        for decision in records:
            anchors.extend(dict(path=p, line=1, via="changed_decision") for p in decision["changed"])
        if not anchors:
            anchors = [dict(path=row["path"], line=row["line"], via="test_gap")
                       for row in _gaps(project, set(project.records))]
    else:
        words = set(_words(" ".join([task, *terms, scope or ""])))
        if words:
            matches = _matches(project, words, records, links)
            anchors.extend(r for r in matches if r["path"] not in files)
        # When introducing a new key, affected SQL may never mention it.
        if scope and not files:
            sql = [p for p in sorted(project.records) if not _TEST.search(p)
                   and re.search(r"(?i)\b(?:select|insert|delete|update|unique)\b", project.files[p])]
            existing = {r["path"] for r in anchors}
            for row in assumptions.scope_leads(project, sql, scope):
                if row["path"] not in existing:
                    existing.add(row["path"])
                    anchors.append(dict(path=row["path"], line=row["line"], via="scope_candidate"))
    data = dict(mode="maintenance" if maintenance else "task", partial=partial or bool(project.skipped),
                skipped=len(project.skipped), totals={})
    if not anchors:
        data.update(status="no_match" if not maintenance else "no_findings")
        return data
    direct = list(dict.fromkeys(r["path"] for r in anchors))
    paths = direct[:max(len(files), min(_MAX_FOCUS, max(6, limit)))]
    tests = _neighbors(project, paths, links)
    selected = set(paths)
    if not maintenance:
        rows = [row for row in review.audit(project) if review.intersects(row, selected)]
        prioritized = risk.rank(project, rows, focus=direct, limit=limit)
    related = [r for r in links if r["source"] in selected or r["target"] in selected]
    order = {p:i for i,p in enumerate(paths)}
    related.sort(key=lambda r: (r["confidence"]!="high",
                                min(order.get(r["source"],99), order.get(r["target"],99))))
    relevant = [r for r in records if selected.intersection(r["files"])]
    relevant.sort(key=lambda r:min(order.get(p,99) for p in r["files"]))
    hypotheses = assumptions.inspect(project, paths, scope=scope, limit=limit+1)
    contracts = list(_contracts(project, paths, related))
    gaps = list(_gaps(project, selected))
    data.update(status="planned", examined=len(paths), more_assumptions=len(hypotheses)>limit,
                bounded=bool(set(direct) - selected) or len(paths)==_MAX_FOCUS)
    sections = dict(anchors=anchors, priorities=[_priority(r) for r in prioritized], relations=related,
                    contracts=contracts, decisions=relevant, assumptions=hypotheses, tests=tests, gaps=gaps)
    for key, rows in sections.items():
        if rows:
            data[key] = rows[:limit]
            if key not in ("priorities", "assumptions"):
                data["totals"][key] = len(rows)
    data["steps"] = list(_steps(prioritized, hypotheses, contracts, tests, gaps, relevant))
    return data


def render(data):
    lines = []
    if data["partial"]:
        lines.append("Partial index or unavailable decision records. Check the sources.")
    if data["status"] == "no_match":
        return "\n".join(lines + ["No task match. Supply a source identifier or an indexed file."])
    if data["status"] == "no_findings":
        return "\n".join(lines + ["No structural findings in the analyzed files."])
    if data["bounded"]:
        lines.append("Limited neighborhood. Narrow the task for more detail.")
    def at(row):
        return f"{row['path']}:{row['line']}"
    for row in data.get("anchors", ()):
        lines.append(f"Start · {at(row)} · {row['via']}")
    for row in data.get("decisions", ()):
        lines.append(f"Decision ({row['status']}) · {at(row)} · {row['title']} · {row['why']}")
    for row in data.get("priorities", ()):
        lines.append(f"Priority {row['score']} · {at(row)} · {row.get('name') or row['rule']} · "
                     + ", ".join(row["reasons"]))
    for row in data.get("relations", ()):
        lines.append(f"{row['kind']} ({row['confidence']}) · {row['source']}:{row['line']} -> "
                     f"{row['target']}:{row['target_line']} · {row['name']}")
    for row in data.get("contracts", ()):
        lines.append(f"Check {row['kind']} · {at(row)} · {row['name']}")
    for row in data.get("assumptions", ()):
        lines.append(f"Possible assumption · {at(row)} · {row['reason']} {row['suggested_test']}")
    for row in data.get("gaps", ()):
        lines.append(f"Verify · {at(row)} · {row['name']} · {row.get('scenario', row['status'])}")
    for row in data.get("tests", ()):
        lines.append(f"Related test · {at(row)} via {row['via']}")
    for row in data["steps"]:
        lines.append(f"Next · {row['action']} · {at(row)}")
    lines.append("Static leads. Verify behavior and coverage separately.")
    return "\n".join(lines)


def report(args):
    from . import preference
    from .integration import RECEIPT
    root = args.root.resolve()
    cache = (bool(args.session) and (root/RECEIPT).is_file()
             and preference.state(root)["status"] == "yes")
    project = Project(root, persist=cache)
    data = plan(project, args.task, files=args.file, terms=args.term, scope=args.scope, limit=args.limit)
    if args.format == "json":
        print(json.dumps(data, ensure_ascii=True, separators=(",", ":")))
    else:
        message = render(data)
        if cache and not args.full:
            from .memory import delta
            key = SimpleNamespace(cmd="plan", session=args.session, file=args.file,
                                  symbol=[args.task, args.term, args.scope], line=None, limit=args.limit)
            message = delta(project.man, key, message)
        if message:
            print(message)
    return 0
