"""Cost signals. No query is executed or copied into the index."""
import ast
from collections import ChainMap, defaultdict
import re

from .import_forms import literal, name_of


_FUNCTION = (ast.AsyncFunctionDef, ast.FunctionDef)
_FOR = (ast.For, ast.AsyncFor)
_COMP = (ast.GeneratorExp, ast.ListComp, ast.DictComp, ast.SetComp)
_SELECT = re.compile(r"^\s*(?:select\b|with\b.*?\bselect\b)", re.I | re.S)
_FILTER = re.compile(r"\b(?:where|and|or)\s+\(*\s*(?:\w+\.)?(\w+)\s*=\s*[:?$%@]", re.I)


def _functions(tree):
    pending = [(tree, "")]
    while pending:
        node, scope = pending.pop()
        if isinstance(node, (*_FUNCTION, ast.ClassDef)):
            scope = f"{scope}.{node.name}" if scope else node.name
            if isinstance(node, _FUNCTION):
                yield scope, node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
                pending.append((child, scope))


def _parents(node):
    parents = {}
    stack = list(node.body)
    while stack:
        stmt = stack.pop()
        if isinstance(stmt, (*_FUNCTION, ast.ClassDef, ast.Lambda)):
            continue
        for child in ast.iter_child_nodes(stmt):
            parents[child] = stmt
            stack.append(child)
    return parents


def _depth(node, parents):
    depth = 0
    child = None
    while parent := parents.get(node):
        if (isinstance(parent, (*_FOR, ast.While)) and node in parent.body
                or isinstance(parent, ast.While) and node is parent.test):
            depth += 1
        if isinstance(parent, _COMP):
    # The first source of a comprehension is evaluated only once.
            first = parent.generators[0]
            if node is not first or child is not first.iter:
                depth += 1
        child, node = node, parent
    return depth


def _column(node, variable):
    if isinstance(node, ast.Subscript) and name_of(node.value) == variable:
        return literal(node.slice)
    if isinstance(node, ast.Attribute) and name_of(node.value) == variable:
        return node.attr
    if (isinstance(node, ast.Call) and name_of(node.func) == variable + ".get" and node.args):
        return literal(node.args[0])


def _searches(nodes):
    """Recognize explicit selection of a single record, not just any filter."""
    for n in nodes:
        if isinstance(n, ast.Call) and name_of(n.func) == "next" and n.args:
            expr = n.args[0]
        elif isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == 0:
            expr = n.value
        elif isinstance(n, _FOR) and len(n.body) == 1 and isinstance(n.body[0], ast.If):
            cond = n.body[0]
            if len(cond.body) == 1 and isinstance(cond.body[0], ast.Return):
                yield n, cond.test
            continue
        else:
            continue
        if isinstance(expr, (ast.GeneratorExp, ast.ListComp)) and len(expr.generators) == 1:
            gen = expr.generators[0]
            if len(gen.ifs) == 1:
                yield gen, gen.ifs[0]


def _source(expr, assigned, shadowed, reads):
    if isinstance(expr, ast.Name):
        expr = assigned.get(expr.id)
    if not isinstance(expr, ast.Call):
        return None
    if (isinstance(expr.func, ast.Attribute) and expr.func.attr == "fetchall"
            and expr.func.value in reads):
        return ["fetchall()", 0, []]
    if not (name := name_of(expr.func)):
        return None
    if name.split(".", 1)[0] in shadowed:
        return None
    if any(isinstance(a, ast.Starred) for a in expr.args) or any(not k.arg for k in expr.keywords):
        return None
    return [name, len(expr.args), [k.arg for k in expr.keywords]]


def _sql(call, assigned):
    if not call.args or not isinstance(call.func, ast.Attribute) or call.func.attr != "execute":
        return ""
    expr = call.args[0]
    while isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        expr = expr.left
    if isinstance(expr, ast.Name):
        expr = assigned.get(expr.id)
    if isinstance(expr, ast.JoinedStr) and expr.values:
        expr = expr.values[0]
    return literal(expr) or ""


def _filters(fn, nodes, reads):
    args = fn.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults + args.kw_defaults
    options = {a.arg: i if i < len(positional) else -1
               for i, (a, d) in enumerate(zip(positional + args.kwonlyargs, defaults))
               if isinstance(d, ast.Constant) and d.value is None}
    if not options:
        return {}
    compared = {field for n in nodes if isinstance(n, ast.Constant)
                for field in _FILTER.findall(literal(n) or "")}
    # The signature alone does not prove the parameter is used in the query.
    values = [call.args[1] for call in reads if len(call.args) == 2]
    bindings = {v.id + ".append" for v in values if isinstance(v, ast.Name)}
    values.extend(n.args[0] for n in nodes if isinstance(n, ast.Call)
                  and n.args and name_of(n.func) in bindings)
    used = {n.id for value in values for n in ast.walk(value) if isinstance(n, ast.Name)}
    return {name: pos for name, pos in options.items() if name in compared and name in used}


def _repeated(body, sql, active=()):
    """The same read and arguments in a linear section of the same transaction."""
    active = set(active)
    seen = {}
    for stmt in body:
        if isinstance(stmt, (*_FUNCTION, ast.ClassDef)):
            continue
        if hasattr(stmt, "body"):
            inner = active.copy()
            if isinstance(stmt, (ast.With, ast.AsyncWith)):
                for item in stmt.items:
                    expr = item.context_expr
                    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute):
                        expr = expr.func.value if expr.func.attr in {"begin", "transaction"} else expr
                    if name := name_of(expr):
                        inner.add(name)
            yield from _repeated(stmt.body, sql, inner)
            seen.clear()
            continue
        for call in ast.walk(stmt):
            if isinstance(call, ast.Name) and isinstance(call.ctx, ast.Store):
                for key in list(seen):
                    if call.id in seen[key][1]:
                        del seen[key]
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                continue
            conn = name_of(call.func.value)
            query = sql.get(call, "")
            if conn and re.match(r"^\s*BEGIN\b", query, re.I):
                active.add(conn)
                seen.clear()
            elif call.func.attr in {"rollback", "commit"} or re.match(r"^\s*(COMMIT|ROLLBACK)\b", query, re.I):
                active.discard(conn)
                seen.clear()
            elif conn in active and _SELECT.match(query):
                key = ast.dump(call)
                if key in seen:
                    yield [call.lineno, seen[key][0]]
                seen[key] = (call.lineno, {n.id for n in ast.walk(call) if isinstance(n, ast.Name)})
            elif call.func.attr in {"execute", "executemany", "executescript"}:
                seen.clear()


def _returns_rows(nodes, assigned):
    for n in nodes:
        if not isinstance(n, ast.Return):
            continue
        expr = assigned.get(n.value.id) if isinstance(n.value, ast.Name) else n.value
        if isinstance(expr, (ast.List, ast.ListComp)):
            return True
        if isinstance(expr, ast.Call) and (name_of(expr.func) in {"sorted", "list"}
                or isinstance(expr.func, ast.Attribute) and expr.func.attr == "fetchall"):
            return True
    return False


def _projections(nodes, assigned, shadowed, reads):
    """Propagate renamed columns once, including when constructing dictionaries."""
    assignments = defaultdict(dict)
    output = defaultdict(dict)
    for name, expr in assigned.items():
        if not isinstance(expr, (ast.Attribute, ast.Subscript)) or not isinstance(expr.value, ast.Name):
            continue
        var = expr.value.id
        field = _column(expr, var)
        if field and field.isidentifier() and len(field) <= 64:
            assignments[var][name] = field
    for n in nodes:
        if isinstance(n, ast.Call) and name_of(n.func) == "dict":
            pairs = ((k.arg, k.value) for k in n.keywords)
        elif isinstance(n, ast.Dict):
            pairs = ((literal(k), v) for k, v in zip(n.keys, n.values))
        else:
            continue
        for key, expr in pairs:
            if not key or not key.isidentifier() or len(key) > 64:
                continue
            if isinstance(expr, ast.Name):
                for var, group in assignments.items():
                    if expr.id in group:
                        output[var][key] = group[expr.id]
            elif isinstance(expr, (ast.Subscript, ast.Attribute)) and isinstance(expr.value, ast.Name):
                var = expr.value.id
                field = _column(expr, var)
                if field and field.isidentifier() and len(field) <= 64:
                    output[var][key] = field
    sources = []
    for gen in nodes:
        if not isinstance(gen, (*_FOR, ast.comprehension)) or not isinstance(gen.target, ast.Name):
            continue
        source = _source(gen.iter, assigned, shadowed, reads)
        if not source or source[0] in {"range", "enumerate", "zip", "fetchall()"}:
            continue
        pair = [source, output.get(gen.target.id, {})]
        if pair not in sources:
            sources.append(pair)
    return sources


def _inspect(fn):
    parents = _parents(fn)
    nodes = [*fn.body, *parents]
    assigned = {}
    shadowed = set()
    if isinstance(fn, _FUNCTION):
        shadowed.update(arg.arg for arg in ast.walk(fn.args) if isinstance(arg, ast.arg))
    for n in nodes:
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            shadowed.add(n.id)
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            name = n.targets[0].id
            assigned[name] = n.value if name not in assigned else None
    calls = [n for n in nodes if isinstance(n, ast.Call)]
    sql = {call: _sql(call, assigned) for call in calls
           if isinstance(call.func, ast.Attribute) and call.func.attr == "execute"}
    reads = [call for call, query in sql.items() if _SELECT.match(query)]
    result = {}
    loops = [[n.lineno, depth] for n in reads if (depth := _depth(n, parents))]
    if loops:
        result["loops"] = loops
    if len(reads) > 1 and (pairs := list(_repeated(fn.body, sql))):
        result["repeats"] = pairs
    searches = []
    for gen, cond in _searches(nodes):
        if not isinstance(gen.target, ast.Name) or not isinstance(cond, ast.Compare):
            continue
        if len(cond.ops) != 1 or not isinstance(cond.ops[0], ast.Eq):
            continue
        source = _source(gen.iter, assigned, shadowed, reads)
        if not source:
            continue
        variable = gen.target.id
        left, right = cond.left, cond.comparators[0]
        for expr, other in ((left, right), (right, left)):
            field = _column(expr, variable)
            if (field and field.isidentifier() and len(field) <= 64
                    and not any(isinstance(n, ast.Name) and n.id == variable for n in ast.walk(other))):
                searches.append([cond.lineno, source, field])
                break
    if searches:
        result["searches"] = searches
    if not isinstance(fn, _FUNCTION) or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in nodes):
        return result
    if not _returns_rows(nodes, assigned):
        return result
    if reads:
        result["reads"] = True
        if filters := _filters(fn, nodes, reads):
            result["filters"] = filters
    if sources := _projections(nodes, assigned, shadowed, reads):
        result["sources"] = sources
    if result:
        result["line"] = fn.lineno
    return result


def facts(tree, path, *, ops=None):
    """JSON query metadata. Do not store SQL, parameters, or function bodies."""
    result = {}
    if any(isinstance(n, (*_FOR, ast.While, ast.With, ast.If, ast.Try, ast.Expr))
           and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)) for n in tree.body):
        if info := _inspect(tree):
            result["<module>"] = info
    if ops is not None and all(name.endswith(("Error", "Exception"))
                               for op in ops for name in op["calls"]):
        return result
    seen = set()
    for scope, fn in _functions(tree):
        if scope in seen:
            result.pop(scope, None)
        elif info := _inspect(fn):
            result[scope] = info
        seen.add(scope)
    return result


def _resolve(man, index, path, name):
    """Follow explicit imports and top-level re-exports without seeking namesakes."""
    record = index.get(path)
    if not record or record.get("error"):
        return None
    if name in record.get("cost", {}):
        return path, name, name
    head, dot, tail = name.partition(".")
    bound = record.get("bindings", {}).get(head)
    if not bound:
        return None
    public = target = bound + dot + tail
    for _ in range(4):
        package, _, symbol = target.rpartition(".")
        rel = package.replace(".", "/")
        candidates = [p for p in (rel + ".py", rel + "/__init__.py") if index.get(p)]
        if len(candidates) != 1:
            return None
        dest = candidates[0]
        entry = index[dest]
        if entry.get("is_test") or entry.get("error"):
            return None
        if target == public and man is not None:
            owner = man.match(dest)
            if owner and owner != man.match(path) and (dest != owner.entry or symbol not in owner.public):
                return None
        if symbol in entry.get("cost", {}):
            return dest, symbol, public
        target = entry.get("bindings", {}).get(symbol)
        if not target:
            return None


def _lookup(man, index, path, source, field, follow=True):
    name, amount, keywords = source
    if name == "fetchall()":
        return ""
    target = _resolve(man, index, path, name)
    if not target:
        return None
    dest, symbol, public = target
    info = index[dest]["cost"][symbol]
    pos = info.get("filters", {}).get(field)
    if pos is not None:
        if field in keywords or 0 <= pos < amount:
            return None
        return f"{public} aceita {field} ({dest}:{info['line']})"
    if follow:
        alternatives = set()
        for call, aliases in info.get("sources", []):
            hint = _lookup(man, index, dest, call, aliases.get(field, field), False)
            if hint:
                alternatives.add(hint)
        if len(alternatives) == 1:
            return alternatives.pop()
    return "" if info.get("reads") else None


def _findings(man, index, path, record):
    for scope, info in record.get("cost", {}).items():
        def row(kind, line, note, key="", high=False):
            return dict(path=path, symbol=scope, line=line, kind=kind,
                        note=note, confidence="high" if high else "candidate",
                        identity=f"{scope}:{kind}:{key}")

        for line, source, field in info.get("searches", []):
            hint = _lookup(man, index, path, source, field)
            if hint is not None:
                note = f"{source[0]} builds a collection to look up a single item."
                note += " " + (hint + "." if hint else "Check whether the query supports filtering.")
                yield row("single_lookup", line, note, source[0] + "." + field, bool(hint))
        for line, depth in info.get("loops", []):
            finding = row("query_in_loop", line, "SELECT inside a loop. Check whether the queries can be batched.")
            finding["depth"] = depth
            yield finding
        for line, first in info.get("repeats", []):
            yield row("repeated_query", line, f"The same transaction also runs this SELECT on line {first}.")


def analyze(man, index, *, previous=None):
    """With a baseline, show only additional occurrences in comparable files."""
    rows = []
    old_index = ChainMap(previous, index) if previous is not None else None
    for path in (previous if previous is not None else index):
        record = index.get(path)
        if not record or record.get("error") or record.get("is_test") or not record.get("cost"):
            continue
        seen = defaultdict(list)
        if previous is not None and (old := previous[path]) is not None:
            if old.get("error"):
                continue
            for row in _findings(man, old_index, path, old):
                seen[row["identity"]].append(row.get("depth", 0))
            for depths in seen.values():
                depths.sort()
        current = _findings(man, index, path, record)
        for row in sorted(current, key=lambda r: -r.get("depth", 0)):
            depths = seen.get(row["identity"])
            if not depths or row.get("depth", 0) > depths.pop():
                rows.append(row)
    return sorted(rows, key=lambda r: (r["confidence"] != "high", r["kind"] != "single_lookup",
                                       r["path"], r["line"]))
