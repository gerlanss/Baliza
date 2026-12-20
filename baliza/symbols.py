"""Symbols, branches and annotations shared by queries and the index."""
import ast
from dataclasses import dataclass
import re

from .concentration import alternatives
from .import_forms import package_target
from .rules import dotted


@dataclass
class Site:
    name: str
    line: int
    body: list
    scope: str
    selector: str | None = None
    kind: str = 'function'
    parameters: tuple = ()

    @property
    def end(self):
        return self.body[-1].end_lineno


def sites(tree):
    """Else and elif belong to a different branch. Do not use the entire if end_lineno."""
    pending = [(tree, "")]
    while pending:
        node, scope = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = f"{scope}.{node.name}" if scope else node.name
            kind = 'class' if isinstance(node, ast.ClassDef) else 'function'
            params = () if kind == 'class' else tuple(
                arg.arg for arg in [*node.args.posonlyargs, *node.args.args])
            yield Site(node.name, node.lineno, node.body, scope, kind=kind, parameters=params)
        for selector, value, body, number in alternatives(node):
            if isinstance(value, str) and value:
                yield Site(value, number, body, scope, selector, 'action')
        for child in reversed(list(ast.iter_child_nodes(node))):
            if isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
                pending.append((child, scope))


def scoped_nodes(site):
    pending = list(reversed(site.body))
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield node
        pending.extend(reversed(list(ast.iter_child_nodes(node))))


def imports(tree, file):
    package = dotted(file)
    if not file.endswith("/__init__.py"):
        package = package.rpartition(".")[0]
    names = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            base = package_target(package, node.level, node.module or "") if node.level else node.module
            if base:
                for item in node.names:
                    names[item.asname or item.name] = f"{base}.{item.name}"
        elif isinstance(node, ast.Import):
            for item in node.names:
                root = item.name.split(".")[0]
                names[item.asname or root] = item.name if item.asname else root
    return names


def decision(lines, line):
    if line < 2:
        return {}
    match = re.fullmatch(r"\s*#\s*baliza:\s*(decision|pending|decisão|pendente)\s+(.+)", lines[line - 2], re.I)
    if not match:
        return {}
    note = match[2].strip()[:300]
    if match[1].casefold() in {"pending", "pendente"}:
        return {"pending": [s.strip() for s in note.split("|") if s.strip()]}
    return {"decision": note}
