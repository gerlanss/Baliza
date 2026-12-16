"""Relações estáticas para consultas locais. Nenhuma inferência comprova execução."""
from collections import defaultdict, deque

from .rules import dotted
from .symbols import decision


def op_key(op):
    return op["path"], op["line"], op["scope"], op["symbol"]


class Links:
    def __init__(self):
        self.ops = {}
        self.outgoing = defaultdict(set)
        self.incoming = defaultdict(set)
        self.lines = {}
        self.public = defaultdict(set)
        self.tests = defaultdict(set)
        self.test_lines = defaultdict(set)
        self.tables = defaultdict(set)
        self.writers = defaultdict(set)
        self.guards = defaultdict(set)
        self.calls = defaultdict(list)

    def connect(self, source, target, line):
        self.outgoing[source].add(target)
        self.incoming[target].add(source)
        self.lines.setdefault((source, target), line)


class _Names:
    """Definições e reexportações. Não associe um atributo pelo nome final isolado."""
    def __init__(self, index):
        self.definitions = {}
        self.aliases = {}
        self.classes = set()
        self.parameters = {}
        for path, record in index.items():
            module = dotted(path)
            for local, imported in record["bindings"].items():
                self.aliases[f"{module}.{local}"] = imported
            for op in record["ops"]:
                if not op["selector"]:
                    name = f"{module}.{op['scope']}"
                    self.definitions[name] = None if name in self.definitions else op_key(op)
                    self.parameters[name] = op.get("parameters", ())
                    if op["kind"] == "class":
                        self.classes.add(name)

    def resolve(self, name):
        for _ in range(6):
            if name in self.definitions:
                return self.definitions[name]
            if name in self.aliases:
                name = self.aliases[name]
            else:
                owner, _, attr = name.rpartition(".")
                if owner not in self.aliases:
                    break
                name = f"{self.aliases[owner]}.{attr}"
        return None

    def call(self, path, record, op, name):
        module = dotted(path)
        head, dot, rest = name.partition(".")
        scope = f"{module}.{op['scope']}"
        if head in ("self", "cls") and dot:
            parent = scope.rpartition(".")[0]
            while parent and parent not in self.classes:
                parent = parent.rpartition(".")[0]
            return self.resolve(f"{parent}.{rest}") if parent else None
        if head in self.parameters.get(scope, ()):
            return None
        if not dot:
            nested = f"{scope}.{head}"
            if nested in self.definitions:
                return self.definitions[nested]
        if head in record["bindings"]:
            return self.resolve(record["bindings"][head] + dot + rest)
        return self.resolve(f"{module}.{name}")


def _argument_map(callee, name, values):
    params = callee.get("parameters", ())
    if name.startswith(("self.", "cls.")) and params and params[0] in ("self", "cls"):
        params = params[1:]
    result = {}
    for slot, value in values.items():
        if slot.isdecimal():
            pos = int(slot)
            if pos >= len(params):
                continue
            slot = params[pos]
        result[slot] = value
    return result


def _calls(record, names, links):
    from .index import token
    branches = defaultdict(list)
    for op in record["ops"]:
        if op["selector"]:
            branches[op["scope"]].append(op)
    for op in record["ops"]:
        source = op_key(op)
        local = [b for b in branches.get(op["scope"], ())
                 if op["line"] < b["line"] <= op["end"]]
        if not op["selector"]:
            for branch in local:
                target = op_key(branch)
                links.connect(source, target, branch["line"])
                gate = (branch["selector"], (token(branch["symbol"]),))
                links.calls[source].append((target, branch["line"], None, [gate]))
        for i, (line, name, _) in enumerate(op.get("call_sites", ())):
            # O mesmo local aparece no escopo da função e na ação mais específica.
            if any(b["line"] <= line <= b["end"] for b in local):
                continue
            target = names.call(op["path"], record, op, name)
            if target is None:
                continue
            links.connect(source, target, line)
            values = op["arguments"][i] if op.get("arguments") else {}
            mapped = _argument_map(links.ops[target], name, values)
            gates = [(field, allowed) for start, end, field, allowed in op.get("conditions", ())
                     if start <= line <= end]
            links.calls[source].append((target, line, mapped, gates))


def _step(bound, params, gates, *, allow_unknown):
    for field, values in gates:
        if field not in bound and allow_unknown:
            continue
        if bound.get(field) not in values:
            return None
    if params is None:  # A ação continua no escopo do despachante.
        return bound
    passed = {}
    for arg, expr in params.items():
        value = bound.get(expr[1:]) if expr.startswith("$") else expr
        if value:
            passed[arg] = value
    return passed


def _link_test(links, test):
    # Transporte os hashes por parâmetro para distinguir ação de outros literais
    # e preserve a primeira linha no teste, inclusive quando ele usa um auxiliar.
    todo = deque([(test, {}, 0, 0)])
    seen = set()
    while todo:
        source, bound, first, depth = todo.popleft()
        state = source, tuple(sorted(bound.items())), first
        if state in seen or depth >= 7:
            continue
        seen.add(state)
        for target, line, params, gates in links.calls.get(source, ()):
            passed = _step(bound, params, gates, allow_unknown=False)
            if passed is None:
                continue
            links.tests[target].add(test)
            links.test_lines[target, test].add(first or line)
            todo.append((target, passed, first or line, depth + 1))


def build_links(man, index):
    """Ligue somente os registros da versão atual, sem reler nem executar fontes."""
    links = Links()
    names = _Names(index)
    roots = []
    for record in index.values():
        for op in record["ops"]:
            key = op_key(op)
            links.ops[key] = op
            if record["is_test"]:
                if op["kind"] == "function" and op["symbol"].startswith("test"):
                    roots.append(key)
                continue
            for table in op["tables"]:
                links.tables[table].add(key)
            for write in op["writes"]:
                links.writers[write.partition(":")[2]].add(key)
            for guard in op["guards"]:
                links.guards[guard["key"]].add(key)
    for module in man.modules.values():
        for name in module.public:
            exported = f"{dotted(module.entry)}.{name}"
            key = names.resolve(exported)
            if key:
                links.public[key].add(exported)
    for record in index.values():
        _calls(record, names, links)
    for root in roots:
        _link_test(links, root)
    return links


def _select(links, path, line, symbol):
    if line is not None and symbol is not None:
        raise ValueError("informe apenas --line ou --symbol")
    local = {k for k in links.ops if k[0] == path}
    exports = {k for k, names in links.public.items()
               if any(n.rpartition(".")[0] == dotted(path) for n in names)}
    if line is None and symbol is None:
        return local | exports, None
    if line is not None:
        matches = [k for k in local if k[1] <= line <= links.ops[k]["end"]]
        if not matches:
            raise ValueError(f"linha fora de uma operação em {path}: {line}")
        target = max(matches, key=lambda k: k[1])
    else:
        matches = {k for k in local if k[3] == symbol or
                   (not links.ops[k]["selector"] and k[2] == symbol)}
        matches.update(k for k in exports if f"{dotted(path)}.{symbol}" in links.public[k])
        if len(matches) != 1:
            reason = "ambíguo, informe --line" if matches else "não encontrado"
            raise ValueError(f"símbolo {symbol!r} {reason}")
        target = matches.pop()
    # Uma classe inclui seus métodos. Uma função inclui suas ações, mas a
    # consulta por ação não herda as demais alternativas do despachante.
    selected = {target}
    parent = links.ops[target]
    for k, op in links.ops.items():
        if (k[0] == target[0] and target[1] < k[1] <= parent["end"] and
                (op["scope"].startswith(parent["scope"] + ".") or
                 op["scope"] == parent["scope"] and op["selector"])):
            selected.add(k)
    return selected, target


def _possible(links, path, bound):
    """Uma porta genérica pode encaminhar a ação, uma chamada literal oposta não."""
    if len(path) == 1:
        return True
    for dest, _, params, gates in links.calls.get(path[0], ()):
        if dest == path[1]:
            passed = _step(bound, params, gates, allow_unknown=True)
            if passed is not None and _possible(links, path[1:], passed):
                return True
    return False


def _neighbors(index, links, selected, reverse=False):
    """Priorize chamadas diretas e mostre portas públicas alcançadas por auxiliares."""
    graph = links.incoming if reverse else links.outgoing
    seen = set(selected)
    todo = deque((k,) for k in sorted(selected))
    found = {}
    while todo:
        path = todo.popleft()
        current, depth = path[-1], len(path) - 1
        if depth >= (3 if reverse else 2):
            continue
        for key in sorted(graph.get(current, ())):
            if key in seen or index[key[0]]["is_test"]:
                continue
            extended = (*path, key)
            if depth and not _possible(links, extended[::-1] if reverse else extended, {}):
                continue
            seen.add(key)
            todo.append(extended)
            if depth and not links.public.get(key):
                continue
            source, dest = (key, current) if reverse else (current, key)
            found[key] = dict(depth=depth + 1, call_path=source[0],
                              call_line=links.lines[source, dest])
    return found


def _location(index, links, key):
    op = links.ops[key]
    row = dict(path=op["path"], line=op["line"], symbol=op["symbol"] if op["selector"] else op["scope"],
               module=index[key[0]]["module"])
    if op["selector"]:
        row.update(scope=op["scope"], selector=op["selector"])
    if key in links.public:
        row["public"] = sorted(links.public[key])
    return row


def _rank(index, links, neighbors):
    rows = []
    modules = set()
    for key in sorted(neighbors, key=lambda k: (neighbors[k]["depth"], k not in links.public, k)):
        row = _location(index, links, key)
        row.update(neighbors[key])
        # Dê espaço a cada módulo antes de repetir símbolos da mesma interface.
        rows.append(((row["depth"], row["module"] in modules), row))
        modules.add(row["module"])
    return [row for _, row in sorted(rows, key=lambda pair: pair[0])]


def _tests(index, links, selected):
    found = {}
    for key in selected:
        op = links.ops[key]
        if index[key[0]]["is_test"] and op["kind"] == "function" and op["symbol"].startswith("test"):
            found[key] = (0, key[1])
        for test in links.tests.get(key, ()):
            rank = (1 if key in links.outgoing.get(test, ()) else 2, min(links.test_lines[key, test]))
            if test not in found or rank < found[test]:
                found[test] = rank
    return {key: dict(_location(index, links, key), evidence="candidate", call_line=found[key][1])
            for key in sorted(found, key=lambda k: ("annotation" not in links.ops[k], found[k][0], k))}


def _decisions(man, index, links, tests, dependencies):
    # Algumas decisões são exercitadas diretamente na API usada pelo alvo.
    # Evidencie esse vínculo indireto sem atribuir cobertura ao teste vizinho.
    via = {test: None for test in tests if "annotation" in links.ops[test]}
    for dep in dependencies:
        for test in sorted(links.incoming.get(dep, ())):
            if index[test[0]]["is_test"] and "annotation" in links.ops[test]:
                via.setdefault(test, dep)
    lines = {}
    for test, dep in via.items():
        path = test[0]
        try:
            if path not in lines:
                lines[path] = man.path(path).read_text(encoding="utf-8-sig").split("\n")
            note = decision(lines[path], test[1])
        except (OSError, ValueError, IndexError):
            continue
        if note:
            row = dict(_location(index, links, test), **note)
            if dep:
                row["via"] = _location(index, links, dep)
            yield row


def _tables(links, selected):
    used = {name for key in selected for name in links.ops[key]["tables"]}
    def scopes(keys):
        return {(k[0], k[2]) for k in keys}
    own = scopes(selected)
    for name in sorted(used):
        writes = links.writers.get(name, set())
        # Não contar o corpo de um if e sua função externa como dois acessos.
        others = scopes(links.tables[name]) - own
        writers = scopes(writes) - own
        yield dict(name=name, access="write" if writes & selected else "read",
                   other_writers=len(writers), other_readers=len(others - writers))


def impact(man, index, file, *, symbol=None, line=None, limit=5):
    if limit < 1:
        raise ValueError("o limite deve ser positivo")
    if not man.path(file).is_file() or file not in index or index[file]["error"]:
        raise ValueError(f"arquivo ausente, inválido ou fora do índice: {file}")
    links = build_links(man, index)
    selected, target = _select(links, file, line, symbol)
    dependencies = _neighbors(index, links, selected)
    consumers = _neighbors(index, links, selected, reverse=True)
    tests = _tests(index, links, selected)
    groups = dict(dependencies=_rank(index, links, dependencies),
                  consumers=_rank(index, links, consumers),
                  tests=list(tests.values()), tables=list(_tables(links, selected)),
                  decisions=list(_decisions(man, index, links, tests, dependencies)))
    return dict(path=file, module=index[file]["module"], limit=limit,
                target=_location(index, links, target) if target else None,
                note="Vínculos estáticos. A cobertura dos testes precisa de verificação.",
                skipped=sum(bool(record["error"]) for record in index.values()),
                totals={k: len(v) for k, v in groups.items()},
                **{k: v[:limit] for k, v in groups.items()})


def _label(row):
    if "public" in row:
        return row["public"][0]
    if "selector" in row:
        return f"{row['scope']}[{row['symbol']}]"
    return row["symbol"]


def render(data):
    title = f"Impacto possível · {data['path']}"
    if data["target"]:
        title += " · " + _label(data["target"])
    lines = [title, data["note"]]
    labels = dict(dependencies="Dependências", consumers="Consumidores", tests="Testes candidatos",
                  decisions="Anotações nos testes", tables="Tabelas")
    for key, label in labels.items():
        rows = data[key]
        if not rows:
            continue
        lines.append(f"{label} · {len(rows)} de {data['totals'][key]}")
        for row in rows:
            if key == "tables":
                access = "escrita" if row["access"] == "write" else "leitura"
                lines.append(f"  {row['name']} · {access} · outras funções com escrita "
                             f"{row['other_writers']}, só leitura {row['other_readers']}")
                continue
            text = f"  {row['path']}:{row['line']} · "
            if key == "decisions":
                text += row.get("decision") or "Pendente · " + " | ".join(row["pending"])
                if "via" in row:
                    text += " · via " + _label(row["via"])
            else:
                text += _label(row)
                if row.get("depth", 0) > 1:
                    text += " (indireto)"
            lines.append(text)
    if not any(data["totals"].values()):
        lines.append("Nenhum vínculo estático identificado.")
    if data["skipped"]:
        lines.append(f"Análise parcial · {data['skipped']} arquivo(s) não analisados.")
    return "\n".join(lines)
