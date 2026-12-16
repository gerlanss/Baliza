"""Preparo repetido em chamadas diretas e origens reutilizáveis no grafo local."""
import ast
from collections import defaultdict
from pathlib import PurePosixPath
import re

from .frameworks import _JS
from .languages import _arrow, _body, _generic_end, _initializer, _pairs, _tokens
from .organization import _GENERATED, _LEXEME, _MAX_CHARS, _SKIP, _digest, _name
from .portable import _TEST, _resolve
from .rules import dotted
from .symbols import imports


_PREPARE = re.compile(
    r"^_?(?:normalize|normalizar|parse|sanitize|sanitizar|formatar|preparar|prepare|"
    r"filter|filtrar|sort|ordenar|map|mapear)(?:[A-Z_]|$)")
_JS_TOKEN = re.compile(r"`(?:\\[\s\S]|[^`\\])*(?:`|\Z)|" + _LEXEME.pattern)
_METHODS = {"filter", "map", "sort", "toSorted", "trim", "toLowerCase", "toUpperCase", "normalize"}
_PY_METHODS = {"strip", "lower", "upper", "casefold", "sort"}
_LEADING = re.compile(r"\s+|//[^\r\n]*|/\*[\s\S]*?\*/")
_DIRECTIVE = re.compile(r"""["']use (client|server)["']""")
_LIMIT = 64


def _directive(text):
    # Avance sem reexaminar espaços e CRLF já consumidos por comentários anteriores.
    prefix = text[:4096]
    if "use " not in prefix:
        return None
    pos = 0
    while ignored := _LEADING.match(prefix, pos):
        pos = ignored.end()
    return _DIRECTIVE.match(prefix, pos)


def _operation(source, steps, line, output):
    return dict(source=source, steps=steps, line=line, output=output)


def _expression(rows, name, args, line, output):
    """Materialize os argumentos preparados na própria chamada com nomes internos."""
    if not args or len(args) > 16:
        return
    names = []
    for arg in args:
        if isinstance(arg, dict):
            arg["output"] = f"@{len(rows)}"
            rows.append(arg)
            arg = arg["output"]
        names.append(arg)
    if any(names):
        rows.append(dict(call=name, args=names, line=line, output=output))


def _split(words, pairs, start, stop, *, params=False):
    """Intervalos entre vírgulas, sem entrar em argumentos ou tipos aninhados."""
    i = start
    while i < stop:
        if words[i] == ",":
            yield start, i
            start = i + 1
        if params and words[i] == "<" and (end := _generic_end(words, i)) > i:
            i = end
        else:
            i = pairs.get(i, i) + 1 if words[i] in ("(", "[", "{") else i + 1
    if start < stop:
        yield start, stop


def _callback(tokens):
    """Ignore apenas renomeação de parâmetros simples, mantendo campos e literais."""
    if tokens[-1:] == [","]:
        tokens = tokens[:-1]
    if "=>" not in tokens:
        return _digest(tokens)
    arg, body = tokens[:tokens.index("=>")], tokens[tokens.index("=>")+1:]
    if arg[:1] == ["("] and arg[-1:] == [")"]:
        arg = arg[1:-1]
    names = arg[::2]
    if (not names or len(names) > 3 or not all(_name(n) for n in names)
            or arg[1::2] != [","] * (len(names)-1) or "=>" in body):
        return _digest(tokens)
    for i, word in enumerate(body):
        if word not in names or i and body[i-1] in {".", "?."} or body[i+1:i+2] == [":"]:
            continue
        if i and body[i-1] in {"{", ","} and body[i+1:i+2] in ([","], ["}"]):
            continue  # A propriedade abreviada também é o nome do campo.
        body[i] = names.index(word)
    return _digest(len(names), body)


def _js_value(words, lines, pairs, start, end, output=None):
    if start >= end or not _name(words[start]):
        return
    source = words[start]
    i = start + 1
    steps = []
    while i < end:
        if (words[i] != "." or words[i+1] not in _METHODS or words[i+2] != "("
                or i+2 not in pairs or len(steps) >= 6):
            return
        stop = pairs[i+2]
        if stop >= end or stop-i > 200:
            return
        steps.append([words[i+1], _callback(words[i+3:stop])])
        i = stop+1
    if not steps:
        return source
    return _operation(source, steps, lines[start+2], output)


def _end(words, lines, pairs, i, stop):
    while i < stop and words[i] != ";":
        i = pairs.get(i, i)+1 if words[i] in ("(", "[", "{") else i+1
        if i < stop and lines[i] != lines[i-1] and words[i] not in (".", "?.") and words[i-1] != "=":
            break
    return i


def _js_rows(words, lines, pairs, start, stop, params, arrow):
    rows, local = [], set(params)
    while start < stop and len(rows) < _LIMIT:
        end = _end(words, lines, pairs, start, stop)
        i, start = start, end+1 if words[end] == ";" else end
        if i == end:
            continue
        output = None
        returning = arrow or words[i] == "return"
        if not arrow and words[i] in ("const", "let", "var"):
            if words[i+1] in ("{", "[") and i+1 in pairs:
                local.update(word for word in words[i+2:pairs[i+1]] if _name(word))
                i = pairs[i+1]+2
            else:
                output = words[i+1]
                i = _initializer(words, pairs, i+1)
                if i is None or not _name(output) or output in local:
                    break
                local.add(output)
        elif returning and not arrow:
            i += 1
        elif not arrow and (words[i] in {"if", "switch", "for", "while", "try"}
                            or not (_name(words[i]) and words[i+1] in {"(", "."})):
            break  # Não vincule dados através de uma reatribuição ou de um desvio.
        if i < end and words[i] == "await":
            i += 1
        if i < end and _name(words[i]) and words[i+1] == "(" and pairs.get(i+1) == end-1:
            if words[i] not in local:
                args = []
                for a, b in _split(words, pairs, i+2, end-1):
                    if words[a:a+3] == [".", ".", "."] or len(args) == 16:
                        break
                    args.append(_js_value(words, lines, pairs, a, b))
                _expression(rows, words[i], args, lines[i], output)
        elif isinstance(value := _js_value(words, lines, pairs, i, end, output), dict):
            rows.append(value)
        elif not output and not returning:
            break
        if returning:
            break
    return rows


def _javascript(text):
    words, lines, last, line = ["", ""], [0, 0], 0, 1
    for match in _JS_TOKEN.finditer(text):
        if match[0].startswith(("//", "/*", "<!--")):
            continue
        if len(words) > 40000:
            return
        line += text.count("\n", last, match.start())
        last = match.start()
        words.append(match[0])
        lines.append(line)
    pairs = _pairs(words)
    words.extend([""]*6)
    lines.extend([line]*6)
    i = 2
    while i < len(words)-6:
        j = i
        i = pairs.get(i, i)+1 if words[i] in ("(", "[", "{") else i+1
        name = words[j+1]
        if not _name(name):
            continue
        if words[j] == "function":
            left = _generic_end(words, j+2)
            if words[left] != "(" or left not in pairs:
                continue
            body = _body(words, pairs, pairs[left]+1, declaration=True)
        elif words[j] in ("let", "var", "const") and (left := _initializer(words, pairs, j+1)):
            body = _arrow(words, pairs, left)
            left = _generic_end(words, left+int(words[left] == "async"))
        else:
            continue
        if body is None or body <= left:
            continue
        if words[left] == "(" and left in pairs:
            params = [words[a] if _name(words[a]) else None
                      for a, _ in _split(words, pairs, left+1, pairs[left], params=True)]
        elif _name(words[left]) and words[left+1] == "=>":
            params = [words[left]]
        else:
            continue
        body += int(words[body] == "=>")
        arrow = words[body] != "{"
        end = _end(words, lines, pairs, body, len(words)-6) if arrow else pairs.get(body)
        if not end or len(params) > 16:
            continue
        i = max(i, end)
        exported = words[j-1-int(words[j-1] == "async")] == "export"
        rows = _js_rows(words, lines, pairs, body+int(not arrow), end, params, arrow)
        yield dict(name=name, line=lines[j], params=params, rows=rows, exported=exported)


def _rename(expression, name):
    for child in ast.walk(expression):
        if isinstance(child, ast.Name) and child.id == name:
            child.id = "@item"


def _py_value(node, output=None):
    """Compreensão simples ou cadeia de operações com um único iterável."""
    steps, line = [], node.lineno
    while isinstance(node, ast.Call) and len(steps) < 6:
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr in _PY_METHODS:
            op, node, other = f.attr, f.value, [*node.args, *node.keywords]
        elif isinstance(f, ast.Name) and f.id in ("list", "sorted", "filter", "map"):
            if f.id in ("filter", "map") and len(node.args) == 2 and not node.keywords:
                op, node, other = f.id, node.args[1], node.args[:1]
            elif f.id in ("list", "sorted") and len(node.args) == 1:
                op, node, other = f.id, node.args[0], node.keywords
                if op == "list":
                    continue
            else:
                return
        else:
            return
        for arg in other:
            fn = arg.value if isinstance(arg, ast.keyword) else arg
            if (isinstance(fn, ast.Lambda) and len(fn.args.args) == 1 and not fn.args.defaults
                    and not fn.args.kwonlyargs and not fn.args.posonlyargs):
                _rename(fn.body, fn.args.args[0].arg)
                fn.args.args[0].arg = "@item"
        steps.append([op, _digest([ast.dump(a) for a in other])])
    if isinstance(node, (ast.ListComp, ast.GeneratorExp)) and len(node.generators) == 1:
        gen = node.generators[0]
        if not isinstance(gen.target, ast.Name) or gen.is_async:
            return
        for expr in [node.elt, *gen.ifs]:
            _rename(expr, gen.target.id)
        if not isinstance(node.elt, ast.Name) or node.elt.id != "@item":
            steps.append(["map", _digest(ast.dump(node.elt))])
        if gen.ifs:
            steps.append(["filter", _digest([ast.dump(cond) for cond in gen.ifs])])
        node = gen.iter
    if isinstance(node, ast.Name) and _name(node.id):
        return _operation(node.id, steps[::-1], line, output) if steps else node.id


def _python(tree):
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not _name(fn.name):
            continue
        params = [a.arg for a in [*fn.args.posonlyargs, *fn.args.args]]
        if len(params) > 16 or not all(_name(p) for p in params):
            continue
        local, rows = set(params), []
        for stmt in fn.body[:_LIMIT]:
            output = None
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                    break
                output = targets[0].id
                if output in local or not _name(output):
                    break
                local.add(output)
            elif not isinstance(stmt, (ast.Expr, ast.Return)):
                break
            node = stmt.value
            if node is None:
                break
            if isinstance(node, ast.Await):
                node = node.value
            if isinstance(value := _py_value(node, output), dict):
                rows.append(value)
            elif isinstance(node, ast.Call) and not node.keywords and len(node.args) <= 16:
                base, suffix = node.func, ""
                if isinstance(base, ast.Attribute) and _name(base.attr):
                    base, suffix = base.value, "." + base.attr
                if (isinstance(base, ast.Name) and _name(base.id) and base.id not in local
                        and not any(isinstance(a, ast.Starred) for a in node.args)):
                    _expression(rows, base.id + suffix, [_py_value(a) for a in node.args], node.lineno, output)
            elif isinstance(stmt, ast.Expr) and not isinstance(node, ast.Constant):
                break
            if isinstance(stmt, ast.Return):
                break
        yield dict(name=fn.name, params=params, line=fn.lineno, rows=rows, exported=not fn.name.startswith("_"))


def facts(path, text):
    """Somente nomes, linhas e resumos das operações. Literais ficam fora do cache."""
    ext = PurePosixPath(path).suffix.lower()
    if (ext not in _JS | {".py"} or len(text) > _MAX_CHARS or _GENERATED.search(text[:1024])
            or path.endswith((".d.ts", ".d.cts", ".d.mts")) or _TEST.search(path) or _SKIP.search(path)):
        return {}
    data = {}
    try:
        if ext == ".py":
            tree = ast.parse(text)
            if names := imports(tree, path):
                data["imports"] = names
            functions = _python(tree)
        else:
            functions = _javascript(text)
        entries = {}
        for fn in functions:
            name = fn["name"]
            if fn["rows"] or fn["exported"] or _PREPARE.match(name):
                entries[name] = None if name in entries else fn
            if len(entries) >= 96:
                break
        if entries:
            data["functions"] = {n: fn for n, fn in entries.items() if fn}
    except (SyntaxError, ValueError, RecursionError):
        return {}
    return data


class _Links:
    """Resolva nomes no instantâneo atual. Uma coincidência global não prova uma chamada."""
    def __init__(self, project):
        self.defs, self.aliases, self.modules = {}, {}, {}
        self.client, self.server = set(), set()
        self.users, self.reverse = defaultdict(set), defaultdict(set)
        modules = {}
        for path in project.records:
            if path.endswith(".py"):
                module = dotted(path)
                modules[module] = None if module in modules else path
        for path, record in project.records.items():
            directive = _directive(project.files[path])
            if directive and directive[1] == "server":
                self.server.add(path)
            elif directive or path.endswith((".jsx", ".tsx", ".vue", ".svelte")):
                self.client.add(path)
            local = record.get("flow")
            if local is None:
                local = facts(path, project.files[path])
            for name, fn in local.get("functions", {}).items():
                self.defs[path, name] = fn
            for row in record["imports"]:
                dest, _ = _resolve(project.files, project.aliases, path, row["source"])
                if dest in project.records:
                    self.reverse[dest].add(path)
                for alias, name in row["names"].items():
                    ref = project.forwards.get((dest, name), (dest, name))
                    self._bind(path, alias, ref)
            for alias, source in local.get("imports", {}).items():
                module, _, name = source.rpartition(".")
                if dest := modules.get(source):
                    self.reverse[dest].add(path)
                    self.modules[path, alias] = dest
                self._bind(path, alias, (modules.get(module), name))
            for row in project.incoming.get(path, ()):
                if row["path"] != path:
                    self.users[path, row["target"]].add(row["path"])

    def _bind(self, path, alias, ref):
        key = path, alias
        self.aliases[key] = ref if self.aliases.get(key, ref) == ref else None
        if ref[0] and path != ref[0]:
            self.users[ref].add(path)
            self.reverse[ref[0]].add(path)

    def target(self, path, call):
        if "." in call:
            alias, name = call.split(".", 1)
            ref = self.modules.get((path, alias)), name
        else:
            key = path, call
            ref = self.aliases.get(key, key)
        if ref in self.defs and (ref[0] == path or self.defs[ref]["exported"]):
            return ref

    def operation(self, path, row):
        if "steps" in row:
            return row
        ref = self.target(path, row["call"])
        args = row["args"]
        if ref and len(args) == 1 and args[0] and _PREPARE.match(ref[1]):
            fn = self.defs[ref]
            direct = any("steps" in op and not op["output"] and [op["source"]] == fn["params"]
                         for op in fn["rows"])
            return dict(_operation(args[0], [[ref[1], _digest(ref)]], row["line"], row["output"]),
                        helper=True, direct=direct)


def _links(project):
    if not hasattr(project, "_flow_links"):
        project._flow_links = _Links(project)
    return project._flow_links


def _repetition(caller, callee, index, call, before, inside):
    path, name = caller
    dest, target = callee
    arg = call["args"][index]
    passed = before["output"] == arg
    # Ao receber o resultado do helper, só aponte repetição se o corpo do helper
    # realmente devolver uma operação reconhecida sobre o próprio parâmetro.
    if passed and before.get("helper") and not before["direct"]:
        return
    common = []
    for a, b in zip(before["steps"], inside["steps"]):
        if a != b:
            break
        common.append(a[0])
    if not common:
        return
    actions = " e ".join(common)
    data = "o resultado" if passed else "a mesma entrada"
    note = f"{name} aplica {actions} e passa {data} a {target}, que repete o preparo."
    if (before["steps"] != inside["steps"] and "filter" in common and "map" not in common
            and all(any(step[0] == "map" for step in op["steps"]) for op in (before, inside))):
        note += " As chamadas a map diferem. Confira as conversões ao compartilhar o filtro."
    else:
        note += " Avalie reutilizar o resultado."
    related = [dict(path=dest, name=target, line=inside["line"]),
               dict(path=path, name=target, line=call["line"])]
    key = _digest("preparo_repetido", caller, callee, index, before["steps"][:len(common)], passed)
    return dict(rule="preparo_repetido", path=path, line=before["line"], related=related,
                note=note, key=key, confidence="medium" if before.get("helper") else "high")


def audit(project):
    """Compare só operações na mesma entrada ou no resultado enviado ao parâmetro."""
    graph = _links(project)
    # Uma única referência por primeira operação. Evita um produto cartesiano
    # quando várias linhas preparam e encaminham a mesma entrada.
    preparations = {}
    for ref, fn in graph.defs.items():
        for row in fn["rows"]:
            if (op := graph.operation(ref[0], row)) and op["source"] in fn["params"]:
                key = ref, fn["params"].index(op["source"]), tuple(op["steps"][0])
                preparations.setdefault(key, op)
    issues = {}
    for caller, fn in graph.defs.items():
        known = defaultdict(dict)
        for row in fn["rows"]:
            if "call" in row and (callee := graph.target(caller[0], row["call"])) and callee != caller:
                for i, arg in enumerate(row["args"]):
                    for signature, before in known.get(arg, {}).items():
                        inside = preparations.get((callee, i, signature))
                        if inside and (result := _repetition(caller, callee, i, row, before, inside)):
                            issues.setdefault(result["key"], result)
            if op := graph.operation(caller[0], row):
                signature = tuple(op["steps"][0])
                known[op["source"]].setdefault(signature, op)
                if op["output"]:
                    known[op["output"]].setdefault(signature, op)
    return sorted(issues.values(), key=lambda r: (r["path"], r["line"], r["key"]))


def _scope(project, findings, path, target):
    """Inclua consumidores e telas ligadas à regra, mesmo sem import direto da tela."""
    focus, direct = {path}, set()
    for row in project.incoming.get(path, ()):
        if row["path"] == path or _TEST.search(row["path"]) or target and row["target"] != target:
            continue
        focus.add(row["path"])
        direct.add((row["path"], row["name"]))
    for consumer, caller in direct:
        for ui in project.incoming.get(consumer, ()):
            if ui["target"] == caller and not _TEST.search(ui["path"]):
                focus.add(ui["path"])
    for row in findings:
        if row["rule"] == "regra_repetida_na_interface" and any(
                ref["path"] == path and (not target or ref["name"] == target) for ref in row["related"]):
            focus.add(row["path"])
    return focus


def _safe(graph, source, consumer):
    """Não encaminhe o domínio para uma tela nem introduza um retorno ao consumidor."""
    if (source == consumer or source in graph.client and consumer not in graph.client
            or source in graph.server and consumer in graph.client):
        return False
    seen, pending = {consumer}, [consumer]
    while pending:
        for parent in graph.reverse.get(pending.pop(), ()):
            if parent == source or len(seen) > 4096:
                return False
            if parent not in seen:
                seen.add(parent)
                pending.append(parent)
    return True


def _evidence(graph, project, path, name):
    uses = graph.users.get((path, name), ())
    tests = sum(bool(_TEST.search(p)) for p in uses)
    return len(uses)-tests, tests, len(project.contracts.get(name, ()))


def _origin(project, graph, row):
    """Desempate cópias públicas por referências. Sem evidência, não escolha pela ordem."""
    refs = [row, *row["related"]]
    kind = {"lista_duplicada": "list", "tipo_duplicado": "type"}.get(row["rule"])
    if not kind:
        if row["rule"] in {"regra_repetida_na_interface", "tipo_repetido"}:
            ref = row["related"][0]
            path = ref["path"]
            if (fn := graph.defs.get((path, ref["name"]))) and fn["exported"]:
                return path, fn, [(row["path"], None)]
        return
    members = []
    for ref in refs:
        path = ref["path"]
        options = [s for s in project.records[path]["organization"].get(kind, ())
                   if s["line"] == ref["line"] and ("name" not in ref or s["name"] == ref["name"])]
        if len(options) == 1:
            members.append((path, options[0]))
    scores = defaultdict(list)
    for path, item in members:
        if item["exported"]:
            users, tests, contracts = _evidence(graph, project, path, item["name"])
            scores[bool(contracts), users, tests].append((path, item))
    if scores and len(choices := scores[max(scores)]) == 1:
        path, source = choices[0]
        return path, source, [(p, s["name"]) for p, s in members if p != path]


def sources(project, findings, path=None, target=None):
    """A origem pertence à declaração. for_paths identifica onde o reuso faz sentido."""
    graph = _links(project)
    findings = list(findings)
    if isinstance(target, str):
        matches = [s for s in project.records[path]["symbols"] if s["name"] == target]
        if len(matches) != 1:
            return []
        target = matches[0]
    scope = _scope(project, findings, path, target and target["name"]) if path else None
    names = None
    if target:
        names = {word for word, line in _tokens(project.files[path], project.language(path), 1)
                 if target["line"] <= line <= target["end"]}
    selected, targets = {}, defaultdict(set)
    for row in findings:
        if scope and row["path"] not in scope and not any(r["path"] in scope for r in row["related"]):
            continue
        if not (origin := _origin(project, graph, row)):
            continue
        source, item, copies = origin
        name = item["name"]
        for p, local in copies:
            if scope and p not in scope:
                continue
            if p == path and target:
                if local and local not in names:
                    continue
                if not local and not target["line"] <= row["line"] <= target["end"]:
                    continue
            if _safe(graph, source, p):
                key = source, name
                targets[key].add(p)
                if key not in selected or row["confidence"] == "high":
                    selected[key] = item, row
    results = []
    for (source, name), (item, row) in selected.items():
        destinations = sorted(targets[source, name])
        users, tests, contracts = _evidence(graph, project, source, name)
        evidence = ["exportado" if not source.endswith(".py") else "público"]
        if users:
            evidence.append(f"referências em {users} arquivo{'s' if users > 1 else ''}")
        if tests:
            evidence.append(f"{tests} arquivo{'s' if tests > 1 else ''} de teste")
        if contracts:
            evidence.append(f"{contracts} contrato{'s' if contracts > 1 else ''}")
        where = " e ".join(PurePosixPath(p).name for p in destinations[:2])
        action = {"tipo_repetido": "derivar o tipo do retorno de",
                  "regra_repetida_na_interface": "compartilhar a regra de"}.get(row["rule"], "reutilizar")
        note = f"Avalie {action} {name} em {where} ({', '.join(evidence)})."
        results.append(dict(path=source, name=name, line=item["line"], confidence=row["confidence"],
                            note=note, for_paths=destinations, consumers=users,
                            tests=tests, contracts=contracts, exported=True))
    return sorted(results, key=lambda r: (
        r["confidence"] != "high", -r["contracts"], -r["consumers"], -r["tests"], r["path"], r["line"]))
