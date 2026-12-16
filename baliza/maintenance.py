"""Maintenance navigation for agents. Never writes comments or invents explanations."""
import ast
from hashlib import sha256
import io
import json
from pathlib import PurePosixPath
import re
import tokenize

from .code_docs import _GENERATED
from .portable import Project, _TEST

# Short questions about local facts. The agent must confirm the reason in code.
_REASONS = {
    "transaction": ("Quais gravações precisam ser atômicas?", "Which writes must succeed together?"),
    "stock": ("Quando o saldo pode chegar a zero?", "When may the balance reach zero?"),
    "interval": ("Quais extremos dos intervalos são inclusivos?", "Which interval endpoints are inclusive?"),
    "race": ("Por que descartar a resposta anterior?", "Why discard the older response?"),
    "rollback": ("Qual estado restaurar em caso de falha?", "What must be restored on failure?"),
    "branch": ("Qual invariante orienta estes ramos?", "Which invariant governs these branches?"),
}
_SAFE = re.compile(r"[\w./@+() \[\]-]{1,112}\Z")
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def _usable(path):
    return (bool(_SAFE.fullmatch(path)) and not path.startswith(("/", "-"))
            and ".." not in PurePosixPath(path).parts)


def _python_notes(text):
    """Do not mistake a SQL literal or a # inside a string for an explanation."""
    tree = ast.parse(text)
    notes = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            notes[tok.start[0]] = tok.string
    if ast.get_docstring(tree):
        notes[-10] = ast.get_docstring(tree)
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.ClassDef, *_FUNCTION)) and ast.get_docstring(fn):
            notes[fn.body[0].lineno] = ast.get_docstring(fn)
    return tree, notes


def _python_decisions(tree):
    for fn in ast.walk(tree):
        if not isinstance(fn, _FUNCTION):
            continue
        pending = list(reversed(fn.body))
        while pending:
            node = pending.pop()
            if isinstance(node, (*_FUNCTION, ast.ClassDef, ast.Lambda)):
                continue
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"execute", "executescript"} and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                    and re.match(r"^\s*BEGIN(?:\s+(?:IMMEDIATE|EXCLUSIVE|DEFERRED|TRANSACTION))?\s*;?\s*$",
                                 node.args[0].value, re.I)):
                yield "transaction", node.lineno, fn
            elif (isinstance(node, ast.If) and isinstance(node.test, ast.BoolOp)
                  and isinstance(node.test.op, ast.And) and len(node.test.values) == 2
                  and all(isinstance(v, ast.Compare) and len(v.ops) == 1
                          and isinstance(v.ops[0], (ast.Lt, ast.Gt)) for v in node.test.values)
                  and any(isinstance(v, ast.Name) and v.id == "timedelta" for v in ast.walk(node.test))):
                yield "interval", node.lineno, fn
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def _decisions(path, text, record):
    if path.endswith(".py"):
        tree, notes = _python_notes(text)
        for kind, line, fn in _python_decisions(tree):
            yield kind, line, fn.name, notes, fn.lineno
        for rule in record.get("stock", {}).get("rules", ()):
            yield "stock", rule["line"], rule["name"], notes, None
    else:
        from .web_notes import facts
        notes = {i: s for i, s in enumerate(text.splitlines(), 1)
                 if s.lstrip().startswith(("//", "/*", "* ", "<!--"))}
        for item in facts(path, text, record):
            yield item["kind"], item["line"], item["name"], notes, None
    for fn in record.get("structure", ()):
        if fn["complexity"] >= 10 and fn["end"] - fn["line"] >= 18:
            yield "branch", fn["line"], fn["name"], notes, None
    yield None, 1, "", notes, None


def _explained(notes, line, header):
    for location in [line-2, line-1, line, line+1, header, header and header+1]:
        text = notes.get(location, "")
        prose = re.sub(r"[\w./-]+\.(?:py|[cm]?[jt]sx?)\b","",text)
        if ("baliza:doc" not in text and "baliza:links" not in text
                and len(re.findall(r"[^\W\d_]{2,}",prose)) >= 5
                and not re.search(r"(?:noqa|type:\s*ignore|pragma:|(?:TODO|FIXME)\b)",text,re.I)):
            return True
    return False


def _one(project, path, links, english):
    text = project.files[path]
    if (not _usable(path) or len(text) > 256*1024
            or _GENERATED.search(text[:1024]) or path.endswith((".d.ts", ".min.js"))):
        return
    record = project.records[path]
    try:
        points = list(_decisions(path, text, record))
    except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
        return
    notes = points[-1][3]
    comments = "\n".join(notes.values())
    links = {k:[p for p in paths if _usable(p)] for k, paths in links.items()}
    # A summary or map in another file does not replace a local reference.
    paths = [p for paths in links.values() for p in paths]
    mentioned = {p.rstrip(".").removeprefix("./") for p in re.findall(r"[\w@+\[\]./-]+",comments)}
    linked = bool(set(paths) & mentioned)
    point = next(((kind,line,name) for kind,line,name,notes,header in points
                  if kind and not _explained(notes,line,header)),None)
    directions = sum(bool(paths) for paths in links.values())
    priority = not _TEST.search(path) and bool(point or (len(paths) >= 2 and directions >= 2 and len(text) >= 750))
    item = dict(path=path)
    if point:
        kind,line,name = point
        item["decision"] = dict(at=line, symbol=name[:70], question=_REASONS[kind][english])
    elif record.get("symbols"):
        item["entry"] = [s["name"][:60] for s in record["symbols"] if not s["name"].startswith("_")][:3]
    if paths:
        item["local_reference"] = linked
        for key, names in links.items():
            if names:
                item[key] = names[:2]
        if any(len(v)>2 for v in links.values()):
            item["more_links"] = True
    if point or (paths and not linked):
        item["key"] = sha256(json.dumps([path,point and point[0],point and point[2],
                                        sorted(paths)[:8] if not linked else []]).encode()).hexdigest()
    return priority, item


def collect(project, selected=None, *, language="pt"):
    from .source_links import graph
    if not hasattr(project,"_source_links"):
        project._source_links = graph(project)
    items = []
    for path in sorted(project.records if selected is None else set(selected) & project.records.keys()):
        if row := _one(project, path, project._source_links[path], language=="en"):
            items.append(row)
    return sorted(items,key=lambda pair:(not pair[0], "decision" not in pair[1], "key" not in pair[1],
                                         pair[1]["path"]))


def integrated(project):
    from .preference import state
    return ((project.root/".baliza/integration/last.json").is_file()
            and state(project.root)["status"] == "yes")


def suggestion(project, paths, ref):
    """One reminder on completion, only when evidence is new and integration is accepted."""
    from .review import baseline
    if not ref or project.skipped or not integrated(project):
        return []
    wanted = [row for important,row in collect(project,paths) if important and "key" in row]
    _, prior = baseline(project, paths, ref)
    if prior is False:
        return []
    previous = {row.get("key") for _,row in collect(prior,paths)} if prior else set()
    from .note_refs import stale
    suggestions = []
    if prior:
        for item in stale(project,prior):
            suggestions.append(dict(path=item["path"],line=item["line"],rule="referencia_desatualizada",
                                    category="validation",severity="aviso",key=_ref_key(item),
                                    note=f"Line {item['line']} · Update the reference to {item['missing']} in the comment."))
    for row in wanted:
        if row["key"] in previous:
            continue
        suggestions.append(dict(path=row["path"],line=row.get("decision",{}).get("at",1),
                     rule="contexto_manutencao",category="validation",severity="aviso",key=row["key"],
                     note="maintain --changed · Document the reason for the decision and useful local paths in code. Avoid repeating the obvious."))
    return suggestions[:16]


def _ref_key(item):
    return sha256(json.dumps([item["path"],item["missing"]]).encode()).hexdigest()


def outdated_notes(project, paths=None, ref=None):
    from .review import baseline
    from .note_refs import stale
    if not ref:
        return stale(project)
    _, prior = baseline(project, paths, ref)
    return stale(project,prior) if prior else []


def report(args):
    from .portable_cli import _changes
    project = Project(args.root, persist=False)
    if not 1 <= args.limit <= 20:
        raise ValueError("provide a limit between 1 and 20")
    changed, ref = _changes(project, args.base) if args.changed else (set(project.records),None)
    selected = changed.copy()
    if args.file:
        if args.file not in project.records:
            raise ValueError("file is outside the index")
        selected &= {args.file}
    if args.apply or args.preview or args.remove:
        from .note_sync import sync
        if args.apply and args.preview:
            raise ValueError("choose --preview or --apply")
        status = sync(project,selected,apply=args.apply,remove=args.remove,single=args.file)
        print(json.dumps(status,ensure_ascii=True))
        return 0 if status["status"] in {"updated","current","stale"} else 2
    outdated = [r for r in outdated_notes(project,changed,ref) if not args.file or r["path"]==args.file]
    rows = collect(project, selected, language=args.language)
    items = [row for important,row in rows if args.file or important and "key" in row]
    english = args.language == "en"
    note = ("Use short local comments for confirmed decisions and relevant project paths. Skip obvious or existing notes."
            if english else "Comente decisões confirmadas e caminhos úteis no próprio arquivo. Evite o óbvio e notas repetidas.")
    data = dict(mode="static",partial=bool(project.skipped), total=len(items),files=items[:args.limit])
    if args.file or args.changed:
        from .decisions import relevant
        if recorded := relevant(project, selected):
            data["decisions"] = recorded[:args.limit]
    if outdated:
        data["stale"] = outdated[:args.limit]
        if args.keys:
            for item in data["stale"]:
                item["key"] = _ref_key(item)
    if not args.keys:
        for item in data["files"]:
            item.pop("key",None)
    if items:
        data["guidance"] = note
    if args.format=="text":
        for record in data.get("decisions", ()):
            print(f"{record['path']} · {record['status']} · {record['title']} · {record['why']}")
        for row in data.get("stale",()):
            print(f"{row['path']}:{row['line']} · {row['missing']} ?")
        for item in data["files"]:
            print(item["path"])
            if decision := item.get("decision"):
                print(f"  {decision['symbol']} @{decision['at']} · {decision['question']}")
            for key in ("imports","used_by","tests"):
                if key in item:
                    print("  " + key + " · " + ", ".join(item[key]))
        if items:
            print(note)
    else:
        print(json.dumps(data,ensure_ascii=True,separators=(",",":")))
    return 0
