"""Pistas locais por operação. Só o explain lê trechos do código vizinho."""
import ast
from collections import Counter
from hashlib import sha256
import re

from .import_forms import literal, name_of


_IDENT = re.compile(r"[a-z_]\w{1,63}\Z", re.ASCII)
_SQL = re.compile(r"^\s*(?:select|with|insert|replace|update|delete)\b")
_TABLE = re.compile(
    r'\b(from|join|insert(?:\s+or\s+\w+)?\s+into|replace\s+into|update|delete\s+from)'
    r'\s+["\x60\[]?([a-z_]\w*)\b')
_KEYWORDS = set("select distinct from where inner left right outer join with on as and or not null "
                "insert into values replace update set delete order group by limit having asc desc "
                "count sum min max case when then else end is like in between returning".split())
_COMMON = {"id", "key", "name", "value", "data", "type", "message", "error"}
_CHECK = ("assert_", "ensure_", "require_", "validate_", "verify_", "check_")


def _field(node):
    if isinstance(node, ast.Subscript):
        return literal(node.slice)
    if isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Store):
        return node.attr
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "get" and node.args:
            return literal(node.args[0])


def features(nodes):
    """Indexa identificadores e linhas, nunca mensagens, consultas ou corpos."""
    terms, calls, tables, writes = set(), set(), set(), set()
    guards = {}
    signatures = {}

    def identifiers(values):
        for value in values:
            word = literal(value)
            if word and _IDENT.fullmatch(word.lower()):
                terms.add(word.lower())

    def guard(keys, stmt, predicate):
        if not keys:
            return
        raw = type(stmt).__name__ + ast.dump(predicate)
        digest = sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()
        for key in keys:
            guards.setdefault(key, stmt.lineno)
            if signatures.setdefault(key, digest) != digest:
                signatures[key] = None  # Vários predicados para o mesmo campo.

    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.lower()
            if _SQL.match(text):
                sql = re.sub(r"'(?:''|[^'])*'", " ", text)
                terms.update(set(re.findall(r"\b[a-z_]\w{1,63}\b", sql)) - _KEYWORDS)
                for verb, table in _TABLE.findall(sql):
                    tables.add(table)
                    if verb not in ("from", "join"):
                        writes.add(f"{verb.split()[0]}:{table}")
        elif isinstance(node, ast.Subscript):
            identifiers([node.slice])
        elif isinstance(node, ast.Dict):
            identifiers(node.keys)
        elif isinstance(node, (ast.List, ast.Tuple)):
            identifiers(node.elts)
        elif isinstance(node, ast.Call) and (name := name_of(node.func)):
            calls.add(name)
            verb = name.split(".")[-1]
            if not verb.endswith(("Error", "Exception")) and verb not in {"print", "log", "info", "debug"}:
                identifiers(node.args)
            if verb in {"insert", "update", "delete", "upsert"}:
                # Formas usuais de adaptadores: insert(tabela, ...) e insert(db, tabela, ...).
                label = next((literal(a) for a in node.args[:2] if literal(a)), "")
                if _IDENT.fullmatch(label.lower()):
                    tables.add(label.lower())
                    writes.add(f"{verb}:{label.lower()}")
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            name = name_of(node.value.func)
            if name and name.split(".")[-1].startswith(_CHECK):
                guard(["call:" + name], node, node.value)
        elif isinstance(node, ast.Assert) or (
            isinstance(node, ast.If) and isinstance(node.body[0], ast.Raise)
        ):
            # Mesmo campo com predicados diferentes não estabelece consenso.
            parts = list(ast.walk(node.test))
            methods = {expr.func for expr in parts if isinstance(expr, ast.Call)}
            keys = []
            for expr in parts:
                if expr in methods:
                    continue
                field = _field(expr)
                if field and _IDENT.fullmatch(field.lower()):
                    keys.append("field:" + field)
            guard(keys, node, node.test)
    return dict(calls=sorted(calls), tables=sorted(tables), terms=sorted(terms),
                writes=sorted(writes), signatures=signatures,
                guards=[dict(key=k, line=v) for k, v in guards.items()])


def _operations(index, path):
    module = index[path]["module"]
    if not module or index[path]["is_test"]:
        return
    for record in index.values():
        if record["is_test"] or record["module"] != module:
            continue
        dispatchers = {op["scope"] for op in record["ops"] if op["selector"]}
        for op in record["ops"]:
            if op["kind"] == "action" or op["kind"] == "function" and op["scope"] not in dispatchers:
                yield op


def _guards(op):
    return {row["key"]: row["line"] for row in op["guards"]}


def _matches(op, operations):
    words = set(op["terms"]) - _COMMON
    calls = {name for name in op["calls"] if not name.endswith(("Error", ".get", ".execute"))
             and name not in {"str", "int", "dict", "list", "len", "print", "isinstance", "float"}}
    tables = set(op["tables"])
    writes = set(op.get("writes", ()))
    for other in operations:
        if op["path"] == other["path"] and op["line"] <= other["end"] and other["line"] <= op["end"]:
            continue
        shared = words.intersection(other["terms"])
        funcs = calls.intersection(other["calls"])
        data = tables.intersection(other["tables"])
        changes = writes.intersection(other.get("writes", ()))
        siblings = (op["selector"] and op["selector"] == other["selector"]
                    and op["scope"] == other["scope"] and op["path"] == other["path"])
        if not (len(shared) >= 2 and (funcs or data or siblings) or len(funcs) >= 2 and (shared or data)):
            continue
        # Uma escrita em comum é mais específica que ler a mesma tabela.
        overlap = len(shared) / max(1, len(words.union(other["terms"]) - _COMMON))
        rank = (bool(changes), len(data), overlap, len(shared) + len(funcs))
        evidence = sorted(data) + sorted(shared - data) + sorted(funcs)
        strong = bool(changes and (len(shared - data) >= 2 or funcs and shared - data))
        yield rank, other, evidence, strong


def similar(man, index, op, limit=3):
    """Uma linha por vizinho, com prioridade para uma verificação diferente."""
    matches = _matches(op, _operations(index, op["path"]))
    refs, sources, known = [], {}, _guards(op)
    for _, other, evidence, _ in sorted(matches, key=lambda m: m[0], reverse=True):
        if len(refs) >= limit:
            break
        path = other["path"]
        guards = _guards(other)
        key = min(guards, key=lambda k: (k in known, guards[k]), default=None)
        line = guards.get(key, other["line"])
        try:
            if path not in sources:
                sources[path] = man.path(path).read_text(encoding="utf-8-sig").split("\n")
            snippet = sources[path][line - 1].strip()
        except (ValueError, OSError, IndexError):
            continue
        reason = "em comum: " + ", ".join(evidence[:5])
        if key:
            reason += " · verifica " + key.split(":", 1)[1]
        refs.append(dict(path=path, line=other["line"], symbol=other["symbol"],
                         kind="similar", evidence="candidate", reason=reason,
                         snippet_line=line, snippet=snippet[:219] + "…" if len(snippet) > 220 else snippet))
    return refs


def _identity(op):
    return op["scope"], op["selector"], op["symbol"]


def missing_guard(man, index, path, old_ops):
    return next(missing_guards(man, index, path, old_ops), None)


def missing_guards(man, index, path, old_ops):
    """Mesma escrita, duas operações distintas e ao menos 90% de consenso."""
    if path not in index:
        return None
    previous = {_identity(op): op for op in old_ops}
    if hasattr(index, "linked"):
        writes = {w for op in index[path]["ops"] for w in op.get("writes", ())}
        related = set(index.linked("write", writes)) | {path}
        index = {p: index[p] for p in sorted(related)}
    operations = list(_operations(index, path))
    for op in operations:
        if op["path"] != path or not op.get("writes"):
            continue
        old = previous.get(_identity(op))
        removed = set(_guards(old)) - _guards(op).keys() if old else set()
        if old and not removed:
            continue
        if not old and any(prior["symbol"] == op["symbol"] or
                           (prior["calls"] == op["calls"] and prior["terms"] == op["terms"])
                           for prior in old_ops):
            continue
        peers = [peer for _, peer, _, strong in _matches(op, operations) if strong]
        if len({peer["symbol"] for peer in peers}) < 2:
            continue
        if not set(op["writes"]).intersection(*(peer["writes"] for peer in peers)):
            continue
        # A delegação para outro validador não prova perda de proteção.
        if any(set(op["calls"]) - set(peer["calls"]) for peer in peers):
            continue
        counts = Counter(k for peer in peers for k in peer["signatures"])
        for key, count in counts.most_common():
            if 10 * count < 9 * len(peers):
                break
            if key in _guards(op) or old and key not in removed:
                continue
            votes = [peer for peer in peers if key in peer["signatures"]]
            predicates = {peer["signatures"][key] for peer in votes}
            if len(predicates) != 1 or None in predicates:
                continue
            if len({peer["symbol"] for peer in votes}) < 2:
                continue
            if len({(peer["path"], _guards(peer)[key]) for peer in votes}) < 2:
                continue
            peer = votes[0]
            loc = _guards(peer)[key]
            label = key.split(":", 1)[1]
            yield dict(path=path, rule="protecao_candidata", severity="aviso",
                        note=f"Linha {op['line']}: {op['symbol']} também precisa verificar "
                             f"{label}? Veja {peer['symbol']} em {peer['path']}:{loc}.")
            break
