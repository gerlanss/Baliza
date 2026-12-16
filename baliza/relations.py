"""Static evidence across language boundaries, rebuilt once per portable snapshot.

Only project paths and declaration names leave this module. Never return query
parameters, SQL bodies, process arguments, or environment values.
"""
import ast
from collections import defaultdict
from pathlib import PurePosixPath
import re

from .frameworks import _HTTP, _JS, _QUOTED, _Source
from .languages import _tokens


def _edge(kind, source, line, target, target_line, name, confidence="candidate"):
    return dict(kind=kind, source=source, line=line, target=target,
                target_line=target_line, name=name, confidence=confidence)


def _segments(url, *, client=False):
    if not url.startswith("/") or "//" in url or len(url) > 512:
        return None
    parts = []
    for part in url.strip("/").split("/") if url != "/" else ():
        if re.fullmatch(r"\$\{[\w$.]+\}" if client else r"\{\w+\}", part):
            parts.append(None)
        elif re.fullmatch(r"[\w.~\-]+", part) and part not in (".", ".."):
            parts.append(part)
        else:
            return None
    return tuple(parts)


def _routes(project):
    # Index by method and path segments. Parameters consume one segment.
    tree = {}
    for path, record in project.records.items():
        for row in record["routes"]:
            parts = _segments(row["route"])
            if row["method"] == "VIEW" or parts is None:
                continue
            node = tree.setdefault(row["method"], {})
            for part in parts:
                node = node.setdefault(part, {})
            node.setdefault("", []).append((path, row))
    return tree


def _endpoint(routes, method, url):
    parts = _segments(re.split(r"[?#]", url, maxsplit=1)[0], client=True)
    if parts is None:
        return
    nodes = [routes[m] for m in (method, "ANY") if m in routes]
    for part in parts:
        steps = (None,) if part is None else (part, None)
        nodes = [n[k] for n in nodes for k in steps if k in n]
        if not nodes or len(nodes) > 64:
            return
    matches = [m for node in nodes for m in node.get("", ())]
    if len(matches) == 1:
        return matches[0]


_REQUEST = re.compile(
    r"(?<![\w.$])(?:(?:window\.|globalThis\.)?fetch|axios\.(get|head|options|post|put|patch|delete))"
    r"\s*(?:<[\w. \[\]]+>)?\s*\(\s*(" + _QUOTED + r")\s*(?=[,)])")


def _fetch_method(source, pos):
    """Require a literal method, or a simple options object omitting it."""
    if source.text[pos] == ")":
        return "GET"
    start = re.compile(r",\s*\{").match(source.text, pos)
    if not start:
        return
    field = start.end()
    depth = 0
    method = None
    for i in range(field, min(len(source.code), field + 4096)):
        char = source.code[i]
        if not depth and char in ",}":
            text = source.text[field:i].strip()
            if text:
                key = re.fullmatch(r"""(?:method|['"]method['"])\s*:\s*(['"])([a-zA-Z]+)\1""", text)
                if key:
                    if method or not re.fullmatch(_HTTP, key[2].upper()):
                        return
                    method = key[2].upper()
                elif not re.fullmatch(r"(?!method\b)[\w$]+(?:\s*:[\s\S]+)?", text):
                    return  # Unknown spread, computed key or getter.
            if char == "}":
                if re.compile(r"\s*,?\s*\)").match(source.text, i + 1):
                    return method or "GET"
                return
            field = i + 1
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth < 0:
                return


def _shadowed(source, record, name):
    if any(name in row["names"] and row["source"] != "axios" for row in record["imports"]):
        return True
    return re.search(rf"\bfunction\s+{name}\b|\b(?:const|let|var)\s+{name}\s*=(?!\s*require\b)"
                     rf"|\bfunction\b[^(){{;]{{0,128}}\([^()]{{0,512}}\b{name}\b[^()]{{0,512}}\)"
                     rf"|(?:\([^()]{{0,512}}\b{name}\b[^()]{{0,512}}\)|\b{name})\s*=>", source.code)


def _http(path, source, routes, record, calls):
    shadow = _shadowed(source, record, "fetch")
    alternate = "baseURL" in source.text or _shadowed(source, record, "axios")
    for match in source.matches(_REQUEST):
        line = source.line(match.start())
        if (match[1] or "fetch", line) not in calls:
            continue
        if (match[1] and alternate) or (shadow and match[0].startswith("fetch")):
            continue
        method = match[1].upper() if match[1] else _fetch_method(source, match.end())
        url = match[2][1:-1]
        if not method or ("${" in url and not match[2].startswith("`")):
            continue
        resolved = _endpoint(routes, method, url)
        if resolved:
            target, row = resolved
            # A separate axios options object can change the target origin.
            configurable = match[1] and source.text[match.end()] == "," and method in {"GET", "DELETE", "HEAD", "OPTIONS"}
            explicit = row["method"] == method and "{" not in row["route"] and not configurable
            if target != path:
                yield _edge("http", path, line, target, row["line"],
                            method + " " + row["route"], "high" if explicit else "candidate")


_DB_METHODS = {"query", "execute", "executemany", "executescript", "exec", "prepare", "run"}
_DB_CALL = re.compile(r"\.(?:" + "|".join(sorted(_DB_METHODS)) + r")\s*\(\s*(" + _QUOTED + r")\s*(?=[,)])")


def _tables(sql, line):
    """Extract simple SQL names, preserving schema qualifiers and source locations."""
    tokens = list(_tokens(sql, "SQL", line))
    words = [t.lower() for t, _ in tokens] + [""] * 7
    statement = None
    for i in range(len(tokens)):
        if not i or words[i-1] == ";":
            statement = words[i]
        if statement not in {"create", "delete", "insert", "replace", "select", "update"}:
            continue
        definition = words[i] in ("table", "view") and "create" in words[max(0, i-3):i]
        if not definition and words[i] not in ("from", "join", "into", "update"):
            continue
        j = i + 1
        if definition and words[j:j+3] == ["if", "not", "exists"]:
            j += 3
        end = j + 2 if words[j+1] == "." else j
        if not (words[j].isidentifier() and words[end].isidentifier()) or words[end + 1] == ".":
            continue
        if words[j] in ("set", "select") or (words[i] in ("from", "join") and words[end+1] == "("):
            continue
        yield definition, "".join(w for w, _ in tokens[j:end+1]), tokens[j][1]


def _record_sql(tables, path, sql, line, *, literal=False):
    for definition, name, pos in _tables(sql, line):
        tables[name][definition].add((path, line if literal else pos))


def _database(tables):
    # A matching table name does not prove two processes use the same database.
    for name, (uses, definitions) in tables.items():
        if len(definitions) == 1:
            target, target_line = next(iter(definitions))
            for source, line in uses:
                if source != target:
                    yield _edge("database", source, line, target, target_line, name)


_RUN = re.compile(r"""(?<![\w.$])(?:(\w+)\.)?(spawnSync|spawn|execFileSync|execFile)\s*\(\s*"""
                  r"""['"](py|python3?|node)['"]\s*,\s*\[\s*['"]([\w./-]+)['"]\s*(?=[,\]])""")


def _process(project, path, line, command, script):
    endings = {"py": (".py",), "python": (".py",), "python3": (".py",),
               "node": (".js", ".cjs", ".mjs")}.get(command)
    if not endings or not re.fullmatch(r"[\w./-]+", script) or ".." in script.split("/"):
        return
    target = script.removeprefix("./")
    # The invocation's working directory is unknown. Only suggest indexed,
    # root-relative files and never traverse filesystem paths from arguments.
    if target != path and target in project.records and target.endswith(endings):
        yield _edge("process", path, line, target, 1, command)


def _javascript(project, path, record, tables, routes):
    text = project.files[path]
    if "child_process" not in text and not any(c["name"] in _DB_METHODS for c in record["calls"]) and not (
            routes and ("fetch" in text or "axios" in text)):
        return
    source = _Source(text)
    calls = {(c["name"], c["line"]) for c in record["calls"]}
    if routes and ("fetch" in text or "axios" in text):
        yield from _http(path, source, routes, record, calls)
    for match in source.matches(_DB_CALL):
        sql = match[1][1:-1]
        if "${" not in sql:
            _record_sql(tables, path, sql, source.line(match.start()), literal=True)
    bindings = {k: v for row in record["imports"] if row["source"] in ("child_process", "node:child_process")
                for k, v in row["names"].items()}
    if bindings:
        for match in source.matches(_RUN):
            namespace, fn, command, script = match.groups()
            if bindings.get(namespace or fn) == ("default" if namespace else fn):
                yield from _process(project, path, source.line(match.start()), command, script)


def _python(project, path, record, tables):
    text = project.files[path]
    if "subprocess" not in text and not any(c["name"] in _DB_METHODS for c in record["calls"]):
        return
    try:
        tree = ast.parse(text)
    except (ValueError, SyntaxError, RecursionError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args or not isinstance(node.func, ast.Attribute):
            continue
        value = node.args[0]
        if node.func.attr in _DB_METHODS and isinstance(value, ast.Constant) and isinstance(value.value, str):
            _record_sql(tables, path, value.value, node.lineno, literal=True)
        elif (getattr(node.func.value, "id", None) == "subprocess"
              and node.func.attr in {"run", "call", "Popen", "check_call", "check_output"}
              and not any(kw.arg in {"cwd", "shell", None} for kw in node.keywords)
              and isinstance(value, (ast.List, ast.Tuple)) and len(value.elts) >= 2
              and all(isinstance(v, ast.Constant) and isinstance(v.value, str) for v in value.elts[:2])):
            yield from _process(project, path, node.lineno, value.elts[0].value, value.elts[1].value)


def _build(project):
    routes = _routes(project)
    tables = defaultdict(lambda: (set(), set()))
    for path, record in project.records.items():
        ext = PurePosixPath(path).suffix.lower()
        if ext == ".py":
            yield from _python(project, path, record, tables)
        elif ext in _JS | {".vue", ".svelte"}:
            yield from _javascript(project, path, record, tables, routes)
        elif project.language(path) == "SQL":
            _record_sql(tables, path, project.files[path], 1)
    yield from _database(tables)
    for source, line, ref, lang in project.contract_refs:
        yield _edge("contract", source, line, ref["path"], ref["line"], ref["name"],
                    "high" if lang else "candidate")


def edges(project):
    """Return directed, line-addressable links without publishing new cache facts."""
    if not hasattr(project, "_relations"):
        links = {(r["source"], r["line"], r["target"], r["target_line"], r["kind"], r["name"]): r
                 for r in _build(project)}
        project._relations = sorted(links.values(), key=lambda r: (
            r["confidence"] != "high", r["source"], r["line"], r["target"], r["target_line"], r["kind"], r["name"]))
    return project._relations


def related(project, path, symbol=None):
    """Filter both endpoints. Python route decorators precede the function span."""
    decorators = set()
    if symbol and path.endswith(".py") and project.records[path]["routes"]:
        try:
            tree = ast.parse(project.files[path])
        except (SyntaxError, ValueError, RecursionError):
            tree = ast.Module(body=[], type_ignores=[])
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.lineno == symbol["line"]:
                decorators.update(d.lineno for d in fn.decorator_list)
    for row in edges(project):
        if row["source"] == path:
            line = row["line"]
        elif row["target"] == path:
            line = row["target_line"]
        else:
            continue
        if not symbol or symbol["line"] <= line <= symbol["end"] or line in decorators:
            yield row.copy()
