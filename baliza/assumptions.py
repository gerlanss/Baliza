"""Find reviewable assumptions in selected code. These are leads, never policy."""
import ast
import re

from .frameworks import _Source, _QUOTED
from .portable import _WEB

_SQL = re.compile(r"(?i)^\s*(select|update|delete|insert|create)\b")
_SQL_COMMENT = re.compile(r"(?s)/\*.*?\*/|--[^\n]*|'(?:''|[^'])*'")
_JS_SQL = re.compile(r"[.](?:query|execute|run|prepare)\s*\(\s*(" + _QUOTED + r")\s*(?=[,)])")
_CHECKS = {
    "fixed_scope": ("A scope identifier has a constant comparison or default.",
                    "Use a second scope and a missing identifier. Verify the intended fallback or rejection."),
    "first_item": ("The first indexed item is selected here.",
                   "Use two different items, change their order and check the selected item."),
    "single_row": ("The query requests a single row.",
                   "Insert two matching rows and verify the selection and ordering rule."),
    "unique": ("A uniqueness constraint may span the proposed scopes.",
               "Try the same key in different scopes and twice in the same scope."),
    "scope_query": ("This literal SQL statement does not mention the proposed scope.",
                    "Use two scopes with overlapping data and check isolation on this operation."),
    "boundary": ("A conditional controls this function.",
                 "Exercise the boundary and its opposite. Check the result and side effects."),
}


def _row(path, line, kind, **details):
    reason, test = _CHECKS[kind]
    return dict(path=path, line=line, kind=kind, confidence="candidate",
                reason=reason, suggested_test=test, **details)


def _sql(path, sql, start, scope):
    if len(sql) > 65536:
        return
    clean = _SQL_COMMENT.sub(lambda m: "\n" * m[0].count("\n") + " ", sql)
    for part in re.finditer(r"[^;]+", clean):
        query = part[0]
        match = _SQL.match(query)
        if not match:
            continue
        operation = match[1].upper()
        def location(position):
            return start + clean.count("\n", 0, part.start() + position)
        scoped = scope and re.search(rf"\b{re.escape(scope)}\b", query, re.I)
        if operation == "CREATE":
            index = re.search(r"\bunique\s+index\b[^(]*\(([^)]+)\)", query, re.I)
            if index:
                if not scope or not re.search(rf"\b{re.escape(scope)}\b", index[1], re.I):
                    yield _row(path, location(index.start()), "unique")
            elif re.search(r"\btable\b", query, re.I):
                for unique in re.finditer(r"\bunique\b(?:\s*\(([^)]+)\))?", query, re.I):
                    if scope and re.search(rf"\b{re.escape(scope)}\b", unique[1] or "", re.I):
                        continue
                    yield _row(path, location(unique.start()), "unique")
            continue
        if operation == "SELECT" and (one := re.search(r"\blimit\s+1\b(?!\.)", query, re.I)):
            yield _row(path, location(one.start()), "single_row")
        if scope and not scoped and re.search(r"\b(?:from|into|update)\s+[\w`\"]+", query, re.I):
            yield _row(path, location(match.start(1)), "scope_query", operation=operation, scope=scope)


def _python(path, text, scope):
    try:
        tree = ast.parse(text)
    except (ValueError, SyntaxError, RecursionError):
        return
    for node in ast.walk(tree):
        if (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
                and type(node.slice.value) is int and node.slice.value == 0
                and isinstance(node.value, (ast.Name, ast.Attribute))):
            yield _row(path, node.lineno, "first_item")
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"execute", "executemany", "executescript", "query", "raw"}
                and node.args and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            arg = node.args[0]
            yield from _sql(path, arg.value, arg.lineno, scope)
        if not scope:
            continue
        if isinstance(node, ast.arguments):
            args = [*node.posonlyargs, *node.args]
            pairs = [*zip(args[-len(node.defaults):], node.defaults), *zip(node.kwonlyargs, node.kw_defaults)]
        elif isinstance(node, ast.Assign):
            pairs = [(target, node.value) for target in node.targets]
        elif (isinstance(node, ast.Compare) and len(node.ops) == 1
              and isinstance(node.ops[0], (ast.Eq, ast.NotEq))):
            pairs = [(node.left, node.comparators[0]), (node.comparators[0], node.left)]
        else:
            continue
        for name, value in pairs:
            field = getattr(name, "id", None) or getattr(name, "arg", None) or getattr(name, "attr", None)
            if (field == scope and isinstance(value, ast.Constant) and type(value.value) in (str, int)):
                yield _row(path, name.lineno, "fixed_scope", scope=scope)


def _web(path, text, scope):
    source = _Source(text)
    for match in source.matches(r"\b[\w$]+\s*\[\s*0\s*\]"):
        yield _row(path, source.line(match.start()), "first_item")
    if scope:
        fixed = rf"""\b{re.escape(scope)}\s*(?:={{1,3}}|!==?|:)\s*(?:\d+\b|['"][^'"\n]+['"])"""
        for match in source.matches(fixed):
            yield _row(path, source.line(match.start()), "fixed_scope", scope=scope)
    for match in source.matches(_JS_SQL):
        if "$" + "{" not in match[1]:
            yield from _sql(path, match[1][1:-1], source.line(match.start(1)), scope)


def _points(project, path, scope):
    text = project.files[path]
    if path.endswith(".py"):
        yield from _python(path, text, scope)
    elif path.endswith(_WEB):
        yield from _web(path, text, scope)
    elif project.language(path) == "SQL":
        yield from _sql(path, text, 1, scope)


def scope_leads(project, paths, scope):
    """One anchor per affected source. A busy table cannot fill every slot."""
    for path in paths:
        for row in _points(project, path, scope):
            if row["kind"] in {"scope_query", "unique"}:
                yield row
                break


def inspect(project, paths, *, scope=None, limit=3):
    """Distinguish possible invariants from verified effects."""
    rows, seen = [], set()
    priority = {"fixed_scope": 0, "scope_query": 1, "unique": 2,
                "single_row": 3, "first_item": 4, "boundary": 5}
    for index, path in enumerate(paths):
        for row in _points(project, path, scope):
            key = path, row["kind"], row.get("operation")
            if key not in seen:
                seen.add(key)
                rows.append((priority[row["kind"]], index, row["line"], row))
        for fn in project.records[path].get("scenarios", {}).get("functions", ()):
            if fn.get("guards"):
                rows.append((priority["boundary"], index, fn["line"],
                             _row(path, fn["line"], "boundary", name=fn["name"])))
    rows.sort(key=lambda r:r[:3])
    return [row for _, _, _, row in rows[:limit]]
