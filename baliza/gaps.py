"""Cenários candidatos a revisão manual. Não executa nem mede a cobertura dos testes."""
import ast
from collections import defaultdict
from functools import lru_cache
import re

from .impact import build_links, op_key
from .import_forms import literal, name_of


_UPDATE = re.compile(r'^\s*update\s+(\w+)\s+set\s+(\w+)\s*=', re.I | re.ASCII)


def _changed(op, previous):
    if previous is None:
        return True
    if op["path"] not in previous:
        return False
    before = previous[op["path"]]
    if before is None:
        return True
    if before.get("error"):
        return False
    matches = [prior for prior in before["ops"] if
               all(prior[field] == op[field] for field in ("kind", "scope", "symbol", "selector"))]
    if not matches:
        return True
    if len(matches) > 1:
        return False
    prior = matches[0]
    if "fingerprint" in op and "fingerprint" in prior:
        return op["fingerprint"] != prior["fingerprint"]
    return any(op.get(f) != prior.get(f) for f in
               ("calls", "tables", "writes", "signatures", "terms", "complexity", "arguments"))


def _groups(index, links):
    """Compare operações com o mesmo predicado e escrita ou chamada resolvida."""
    groups = defaultdict(set)
    for file in index.values():
        if file["error"] or file["is_test"] or not file["module"]:
            continue
        dispatchers = {o["scope"] for o in file["ops"] if o["selector"]}
        for op in file["ops"]:
            if op["kind"] == "class":
                continue
            if not op["selector"] and op["scope"] in dispatchers:
                continue
            key = op_key(op)
            shared = set(op["writes"])
            if not shared and op["signatures"]:
                shared.update("call:" + dst[0] + ":" + dst[2] for dst in links.outgoing[key]
                              if not links.ops[dst]["selector"])
            if not shared:
                continue
            # O predicado também pode estar num validador importado diretamente.
            for other in {key} | links.outgoing[key]:
                check = links.ops[other]
                if other != key and (check["selector"] or check["writes"]):
                    continue
                for guard, sig in check["signatures"].items():
                    if not sig or guard == "field:id":
                        continue
                    for item in shared:
                        if item.startswith("call:") and other != key:
                            continue
                        groups[file["module"], item, guard, sig].add(key)
    return groups


def _edge(value):
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        return isinstance(value.operand, ast.Constant) and type(value.operand.value) in (int, float)
    return isinstance(value, ast.Constant) and value.value in (0, None, "")


def _body(node):
    """Uma função definida dentro do teste pode nem ter sido chamada."""
    stack = list(reversed(node.body))
    while stack:
        child = stack.pop()
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield child
        stack.extend(reversed(list(ast.iter_child_nodes(child))))


def _scenarios(node, anchors):
    """Considere a chamada ligada à operação, não qualquer asserção no teste."""
    mutations = []
    concurrent = set()
    assertions = set()
    for call in _body(node):
        if isinstance(call, ast.Assert):
            assertions.add(call.lineno)
        if not isinstance(call, ast.Call):
            continue
        name = (name_of(call.func) or "").split(".")[-1]
        if name == "execute" and call.args:
            match = _UPDATE.match(literal(call.args[0]) or "")
            if match:
                mutations.append((call.lineno, match[1].lower(), match[2].lower()))
        if name in ("gather", "create_task") and len(call.args) >= (2 if name == "gather" else 1):
            concurrent.update(arg.lineno for arg in call.args if isinstance(arg, ast.Call)
                              and arg.lineno in anchors)
        if name.startswith("assert"):
            assertions.add(call.lineno)
    if concurrent and assertions and max(assertions) >= min(concurrent):
        yield ("concurrency", "", ""), min(concurrent)
    for block in _body(node):
        if not isinstance(block, (ast.With, ast.AsyncWith)):
            continue
        errors = set()
        for item in block.items:
            call = item.context_expr
            if isinstance(call, ast.Call) and call.args:
                name = (name_of(call.func) or "").split(".")[-1]
                if name in ("assertRaises", "assertRaisesRegex", "raises"):
                    errors.add(name_of(call.args[0]))
        if not errors:
            continue
        for part in _body(block):
            if not isinstance(part, ast.Call) or part.lineno not in anchors:
                continue
            if "PermissionError" in errors:
                yield ("role", "", ""), part.lineno
                continue
            for line, table, field in mutations:
                if 0 < part.lineno - line <= 10:
                    yield ("update", table, field), part.lineno
            for arg in ast.walk(part):
                if isinstance(arg, ast.keyword) and arg.arg and _edge(arg.value):
                    yield ("argument", "", arg.arg), part.lineno
                if isinstance(arg, ast.Dict):
                    for key, value in zip(arg.keys, arg.values):
                        if literal(key) and _edge(value):
                            yield ("argument", "", literal(key)), part.lineno


def _label(kind, table, field):
    if kind == "update":
        return f"recusa após alterar {table}.{field}"
    if kind == "argument":
        return f"recusa de valor limite em {field}"
    if kind == "role":
        return "recusa com PermissionError"
    return "chamadas assíncronas concorrentes com asserção"


def analyze(man, index, *, previous=None):
    """Somente indícios, com exemplo atribuído a um teste específico."""
    if previous == {}:
        return []
    links = build_links(man, index)
    unreadable = [path for path, file in index.items() if file["is_test"] and file["error"]]
    incomplete = {m.name for m in man.modules.values() if any(
        p == root or p.startswith(root + "/") for root in m.tests for p in unreadable)}

    @lru_cache(None)
    def methods(path):
        tree = ast.parse(man.path(path).read_text(encoding="utf-8-sig"))
        return {n.lineno: n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    @lru_cache(None)
    def evidence(key):
        cases = {}
        for test in sorted(links.tests[key]):
            op = links.ops[test]
            method = methods(op["path"])[op["line"]]
            for scenario, line in _scenarios(method, links.test_lines[key, test]):
                cases.setdefault(scenario, dict(path=op["path"], line=line, symbol=op["scope"]))
        return cases

    candidates = defaultdict(dict)
    for (module, relation, guard, _), members in sorted(_groups(index, links).items()):
        # Um teste ilegível pode conter justamente o cenário procurado.
        if len(members) < 2 or module in incomplete:
            continue
        targets = [k for k in sorted(members) if _changed(links.ops[k], previous)]
        if not targets:
            continue
        examples = {}
        try:
            for key in sorted(members):
                for case, test in evidence(key).items():
                    kind, table, field = case
                    if field and guard != f"field:{field}":
                        continue
                    if table and table != relation.partition(":")[2]:
                        continue
                    examples.setdefault(case, (key, test))
        except (OSError, KeyError, ValueError, SyntaxError, RecursionError):
            continue
        for target in targets:
            for case, (key, test) in examples.items():
                if case in evidence(target):
                    continue
                peer = links.ops[key]
                candidates[target].setdefault(case, dict(
                    kind=case[0], scenario=_label(*case), relation=relation, guard=guard,
                    peer=dict(path=peer["path"], line=peer["line"], symbol=peer["symbol"]),
                    test=test))
    rows = []
    for target, hits in sorted(candidates.items()):
        op = links.ops[target]
        examples = list(hits.values())[:3]
        rows.append(dict(path=op["path"], line=op["line"], symbol=op["symbol"],
                         evidence="candidate", examples=examples,
                         note="Conferir " + ", ".join(ex["scenario"] for ex in examples) + "."))
    return rows


def render(rows):
    lines = []
    for row in rows:
        lines.append(f"  {row['path']}:{row['line']} · {row['symbol']} · {row['note']}")
        for example in row["examples"]:
            test = example["test"]
            lines.append(f"    {example['peer']['symbol']} · {test['path']}:{test['line']} · {test['symbol']}")
    return "\n".join(lines)
