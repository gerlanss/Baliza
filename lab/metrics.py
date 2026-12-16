"""Static, in-memory measures of a source snapshot. No imports or execution of project code.

Production includes Python, JS, CSS and HTML outside docs and conventional test paths.
Lines and largest count nonblank physical lines, including comments. Tests count Python
test* functions and methods in test files, regardless of discovery, skips or execution.
Functions, complexity and duplicates cover production Python def/async def only.
Complexity is the highest branch score (base 1, plus decision points below). Duplicates
count excess copies of matching AST bodies with 3+ statements, ignoring signatures,
docstrings and formatting but preserving identifiers and literal values.

Edges are explicit local Python imports (project or package root, most specific module)
and lexical JS references (relative literal imports, re-exports and require). No implicit
package loading, runtime resolution or HTML asset links. Cycles count strongly connected
groups, including self-imports. Unparseable Python contributes file size only.
The display graph also shows test imports, package membership, and static evidence
of local web links. These extra relationships do not enter the production scores.
"""

import ast
import posixpath as path
import re
from collections import defaultdict

if __package__:
    from .relationships import web_links
else:
    from relationships import web_links


_JS = (".js", ".mjs", ".cjs")
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_JS_REF = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/"""
    r"""|\b(?:import\s*(?:\(\s*)?|require\s*\(\s*|from\s*)['"](\.{1,2}/[^'"]+)['"]"""
    r"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`"""
)


def _kind(name):
    *dirs, file = name.lower().split("/")
    if not file.endswith((".py", ".html", ".htm", ".css", *_JS)) or {"docs", "doc"} & set(dirs):
        return "other"
    stem = path.splitext(file)[0]
    if ({"test", "tests", "__tests__"} & set(dirs) or stem in {"test", "tests", "conftest"}
            or stem.startswith("test_") or stem.endswith(("_test", ".test", ".spec"))):
        return "test"
    return "prod"


def _js_edges(name, text, prod):
    for match in _JS_REF.finditer(text):
        if ref := match[1]:
            base = path.normpath(path.join(path.dirname(name), re.split("[?#]", ref)[0]))
            for suffix in ("", *_JS, "/index.js"):
                if base + suffix in prod:
                    yield base + suffix
                    break


def _python_edges(name, tree, prod):
    root = path.dirname(name)
    while root and path.join(root, "__init__.py") in prod:
        root = path.dirname(root)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            level, base = 0, ""
        elif isinstance(node, ast.ImportFrom):
            level, base = node.level, (node.module or "").replace(".", "/")
        else:
            continue
        if level > len(name.split("/")) - 1:
            continue
        roots = ("/".join(name.split("/")[:-level]),) if level else ("", root)
        for alias in node.names:
            target = path.join(base, alias.name.replace(".", "/"))
            candidates = (path.join(prefix, module) + suffix for prefix in roots
                          for module in (target, base) if module
                          for suffix in ("/__init__.py", ".py"))
            if dest := next((p for p in candidates if p in prod), None):
                yield dest
            elif level and not base:
                package = path.join(roots[0], "__init__.py")
                if package != name and package in prod:
                    yield package


def _cycles(edges):
    """Kosaraju's two passes, with an explicit stack for long import chains."""
    graph, reverse = defaultdict(set), defaultdict(set)
    for a, b in edges:
        graph[a].add(b)
        reverse[b].add(a)
    seen, order = set(), []
    for start in list(graph):
        stack = [(start, False)]
        while stack:
            vertex, done = stack.pop()
            if done:
                order.append(vertex)
            elif vertex not in seen:
                seen.add(vertex)
                stack.append((vertex, True))
                stack.extend((v, False) for v in graph[vertex] - seen)
    groups = []
    while order:
        start = order.pop()
        if start not in seen:
            continue
        group = {start}
        pending = [start]
        while pending:
            more = (reverse[pending.pop()] & seen) - group
            pending.extend(more)
            group.update(more)
        seen -= group
        if len(group) > 1 or start in graph[start]:
            groups.append(sorted(group))
    return sorted(groups)


def _measure(fn):
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    score, statements = 1, 0
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (*_DEFS, ast.Lambda, ast.ClassDef)):
            continue
        statements += isinstance(node, ast.stmt)
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While,
                             ast.ExceptHandler, ast.match_case)):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        pending.extend(ast.iter_child_nodes(node))
    return score, ast.dump(ast.Module(body=body, type_ignores=[])) if statements >= 3 else None


def inspect_tree(files: dict[str, str]) -> dict:
    """Measure a mapping from relative POSIX paths to decoded source text."""
    kinds = {name: _kind(name) for name in sorted(files)}
    prod = {name for name in kinds if kinds[name] == "prod"}
    nodes = {name: sum(bool(s.strip()) for s in files[name].splitlines())
             for name, kind in kinds.items() if kind != "other"}
    links, trees = set(), {}
    sizes, errors, scores = {}, {}, {}
    edges, copies = set(), defaultdict(list)
    tests = 0
    for name, kind in kinds.items():
        text = files[name]
        if kind == "prod":
            sizes[name] = nodes[name]
            if name.endswith(_JS):
                edges.update((name, dest) for dest in _js_edges(name, text, prod))
        elif kind == "test" and name.endswith(_JS):
            links.update((name, dest, "test") for dest in _js_edges(name, text, nodes))
        if kind == "other" or not name.endswith(".py"):
            continue
        try:
            # CPython can try reopening the filename to report syntax errors.
            tree = ast.parse(text, filename="")
        except SyntaxError as exc:
            errors[name] = f"line {exc.lineno}: {exc.msg}"
            continue
        except (ValueError, RecursionError) as exc:
            errors[name] = str(exc)
            continue
        folder, filename = path.split(name)
        if filename == "__init__.py":
            folder = path.dirname(folder)
        package = path.join(folder, "__init__.py")
        if folder and package in nodes:
            links.add((name, package, "package"))
        if kind == "test":
            links.update((name, dest, "test") for dest in _python_edges(name, tree, nodes))
            scopes = [tree, *(n for n in tree.body if isinstance(n, ast.ClassDef))]
            tests += sum(isinstance(n, _DEFS) and n.name.startswith("test")
                         for scope in scopes for n in scope.body)
            continue
        trees[name] = tree
        edges.update((name, dest) for dest in _python_edges(name, tree, prod))
        for fn in (n for n in ast.walk(tree) if isinstance(n, _DEFS)):
            key = f"{name}:{fn.lineno} {fn.name}"
            scores[key], body = _measure(fn)
            if body:
                copies[body].append(key)
    cycles = _cycles(edges)
    links.update((a, b, "import") for a, b in edges)
    links.update(web_links(files, prod, trees))
    duplicates = [group for group in copies.values() if len(group) > 1]
    return {
        "graph_nodes": nodes, "graph_links": [list(link) for link in sorted(links)],
        "edges": [list(pair) for pair in sorted(edges)], "cycles": len(cycles),
        "duplicates": sum(len(group) - 1 for group in duplicates),
        "largest": max(sizes.values(), default=0), "lines": sum(sizes.values()),
        "complexity": max(scores.values(), default=0), "functions": len(scores),
        "prod": len(prod), "tests": tests,
        "details": {
            "module_lines": dict(sorted(sizes.items(), key=lambda p: -p[1])),
            "cycle_groups": cycles, "duplicate_bodies": duplicates,
            "complexity_top": dict(sorted(scores.items(), key=lambda p: -p[1])[:10]),
            "test_files": [name for name in kinds if kinds[name] == "test"],
            "parse_errors": errors,
        },
    }
