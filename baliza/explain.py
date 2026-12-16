"""Localização estática. Uma referência de código não comprova execução."""
import ast
from collections import Counter

from .index import collect, local_cache, token
from .similarity import features, similar
from .symbols import decision, scoped_nodes, sites
from .import_forms import name_of
from .rules import dotted


def delegate(site):
    if site.selector and len(site.body) == 1 and isinstance(site.body[0], ast.Return):
        value = site.body[0].value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
            return value.func.id
    return None


def choose(entries, line, symbol):
    if symbol is not None:
        found = [s for s in entries if s.name == symbol or (not s.selector and s.scope == symbol)]
        # Um ramo que apenas encaminha para a função homônima não é outra implementação.
        if len(found) == 2 and any(delegate(s) == symbol for s in found):
            found = [s for s in found if s.kind == "function" and s.scope == symbol] or found
        if len(found) != 1:
            why = "ambíguo, informe --line" if found else "não encontrado"
            raise ValueError(f"símbolo {symbol!r} {why}")
        return found[0]
    matches = [s for s in entries if s.line <= line <= s.end]
    return max(matches, key=lambda s: s.line, default=None)


def terms_in(nodes):
    return set(features(nodes)["terms"])


def neighbor(target, entries, file, lines):
    """Priorize uma condição com vários termos em comum, sem inferir causalidade."""
    terms = terms_in(scoped_nodes(target))
    best = None
    score = (0, 0)
    for other in entries:
        if (other is target or other.scope != target.scope or
                other.selector != target.selector or other.name == target.name):
            continue
        common = terms & terms_in(scoped_nodes(other))
        if len(common) < 2:
            continue
        guard = set()
        loc = other.line
        for node in scoped_nodes(other):
            if isinstance(node, ast.If):
                shared = terms & terms_in(ast.walk(node.test))
                if len(shared) > len(guard):
                    guard, loc = shared, node.lineno
        rank = (len(guard), len(common))
        if rank > score:
            score = rank
            keys = ", ".join(sorted(guard or common)[:5])
            best = dict(kind="operation", evidence="candidate", path=file,
                        line=other.line, symbol=other.name, snippet_line=loc,
                        snippet=snippet(lines, loc),
                        reason=f"mesmo seletor {other.selector} e termos em comum nos literais ({keys})")
    return best


def snippet(lines, number):
    text = lines[number - 1].strip()
    return text[:219] + "…" if len(text) > 220 else text


def call_names(man, file, target, entries, index):
    mod = man.match(file)
    source = target.scope
    local = {source}
    # Um despachante pode ser chamado por uma operação pública no mesmo arquivo.
    if target.selector and mod:
        for site in entries:
            if not site.selector and site.scope in mod.public and any(
                isinstance(n, ast.Call) and name_of(n.func) == source for n in scoped_nodes(site)
            ):
                local.add(site.scope)
    qualified = {f"{dotted(file)}.{name}" for name in local}
    exported = []
    if mod and file != mod.entry:
        bindings = index.get(mod.entry, {}).get("bindings", {})
        for name in sorted(mod.public):
            if bindings.get(name) in qualified:
                exported.append(f"{dotted(mod.entry)}.{name}")
        qualified.update(exported)
    elif mod:
        exported = [f"{dotted(file)}.{name}" for name in sorted(local & mod.public)]
    return local, qualified, exported


def selector_slots(entries, site, local, qualified, exports, bindings):
    """Só use um literal do argumento que seleciona o ramo, quando conhecido."""
    if not site.selector:
        return {}
    functions = {s.scope:s for s in entries if s.kind == "function" and s.scope in local}
    slots = {}
    for scope, fn in functions.items():
        if site.selector in fn.parameters:
            slots[scope] = (site.selector, str(fn.parameters.index(site.selector)))
    for name in qualified:
        source = bindings.get(name.rpartition(".")[2], name) if name in exports else name
        scope = source.rpartition(".")[2]
        if scope in slots:
            slots[name] = slots[scope]
    return slots


def find_call(op, local, qualified, bindings, target, related, delegated, slots):
    indirect = None
    target_token = token(target.name) if target.selector else None
    for i, (line, name, args) in enumerate(op["call_sites"]):
        head, dot, tail = name.partition(".")
        resolved = bindings.get(head, head) + dot + tail
        values = op["arguments"][i]
        def literals(mapping):
            keys = mapping.get(resolved) or mapping.get(name)
            return [values.get(key) for key in keys] if keys else args
        if resolved in qualified or name in local:
            if not target.selector or target_token in literals(slots):
                return line, name, None
            if related and token(related["symbol"]) in literals(slots) and not indirect:
                indirect = line, name, related["symbol"]
        elif not indirect:
            for literal_name, exports, mapping in delegated:
                if resolved in exports and token(literal_name) in literals(mapping):
                    indirect = line, name, literal_name
                    break
    return indirect


def references(man, file, mods, target, entries, lines, index):
    related = neighbor(target, entries, file, lines) if target.selector else None
    local, qualified, exported = call_names(man, file, target, entries, index)
    mod = man.match(file)
    bindings = index.get(mod.entry, {}).get("bindings", {}) if mod and file != mod.entry else {}
    slots = selector_slots(entries, target, local, qualified, exported, bindings)
    delegated = []
    for site in entries:
        if not target.selector and delegate(site) == target.scope:
            funcs, names, exports = call_names(man, file, site, entries, index)
            delegated.append((site.name, names, selector_slots(entries, site, funcs, names, exports, bindings)))

    roots = {p for m in mods for p in m.tests}
    direct, indirect, callers = [], [], []
    skipped = 0
    relevant = index.linked("call", qualified | {n for _, names, _ in delegated for n in names})
    for rel, record in index.items():
        is_test = any(rel == p or rel.startswith(p + "/") for p in roots)
        if not is_test and not record["module"]:
            continue
        if record["error"]:
            skipped += 1
            continue
        if rel != file and rel not in relevant:
            continue
        text = lines if rel == file else None
        for op in record["ops"]:
            if op["selector"] or (is_test and not op["symbol"].startswith("test")):
                continue
            if rel == file and op["scope"] == target.scope:
                continue
            found = find_call(op, local if rel == file else (), qualified, record["bindings"],
                              target, related, delegated, slots)
            if not found:
                continue
            number, name, via = found
            try:
                if text is None:
                    text = man.path(rel).read_text(encoding="utf-8-sig").split("\n")
                excerpt = snippet(text, number)
                note = decision(text, op["line"]) if is_test else {}
            except (OSError, ValueError, IndexError):
                skipped += 1
                break
            label = f" com o literal {via or target.name!r}" if target.selector or via else ""
            row = dict(kind="test" if is_test else "call", path=rel, line=op["line"],
                       snippet_line=number, snippet=excerpt, symbol=op["scope"],
                       evidence="candidate" if is_test or via else "observed",
                       reason=f"chamada a {name}{label}", **note)
            if via:
                row["reason"] += " (vínculo indireto)"
                row["via"] = via
            (indirect if is_test and via else direct if is_test else callers).append(row)
    for group in (direct, indirect):
        group.sort(key=lambda row: not ("decision" in row or "pending" in row))
    ordered = ([related] if related else []) + direct[:1] + indirect[:1] + callers + direct[1:] + indirect[1:]
    return ordered[:3], skipped, exported


def analogues(man, file, target, index):
    ops = index.get(file, {}).get("ops", [])
    matches = [op for op in ops if op["line"] == target.line and op["symbol"] == target.name]
    if name := delegate(target):
        referred = [op for op in ops if op["kind"] == "function" and op["scope"] == name]
        if len(referred) == 1:
            matches = referred
    return similar(man, index, matches[0]) if len(matches) == 1 else []


def _focus(man, index, file, target, lines):
    """Em testes compartilhados, parta dos métodos selecionados, não da pasta."""
    record = index.get(file)
    if not record or not record["is_test"] or record["error"]:
        return None
    functions = [op for op in record["ops"] if op["kind"] == "function"]
    by_scope = {op["scope"]: op for op in functions}
    if target and target.kind == "class":
        selected = [op for op in functions if op["scope"].rpartition(".")[0] == target.scope
                    and op["symbol"].startswith("test")]
    elif target:
        selected = [op for op in functions if op["scope"] == target.scope]
    else:
        selected = [op for op in functions if op["symbol"].startswith("test")]
    if not selected:
        return None
    modules = {dotted(m.root):m.name for m in man.modules.values()}
    ranked, cases = Counter(), []
    for op in selected:
        todo, seen, calls = [op], set(), {}
        while todo:
            current = todo.pop()
            if current["scope"] in seen:
                continue
            seen.add(current["scope"])
            for name in current["calls"]:
                head, dot, tail = name.partition(".")
                if head in ("self", "cls"):
                    owner = current["scope"].rpartition(".")[0]
                    helper = by_scope.get(f"{owner}.{tail}")
                else:
                    helper = by_scope.get(name)
                if helper:
                    todo.append(helper)
                    continue
                if head not in record["bindings"]:
                    continue
                resolved = record["bindings"][head] + dot + tail
                base = resolved
                while base and base not in modules:
                    base = base.rpartition(".")[0]
                if base:
                    calls[resolved] = modules[base]
        ranked.update(sorted(set(calls.values())))
        cases.append(dict(line=op["line"], symbol=op["symbol"], calls=sorted(calls),
                          **decision(lines, op["line"])))
    cases.sort(key=lambda row: not ("decision" in row or "pending" in row))
    return dict(modules=[name for name, _ in ranked.most_common()], cases=cases)


def explain(man, file, *, line=None, symbol=None):
    path = man.path(file)
    if not path.is_file():
        raise ValueError(f"arquivo não encontrado: {file}")
    mod = man.match(file)
    mods = [mod] if mod else [m for m in man.modules.values()
                              if any(file == t or file.startswith(t + "/") for t in m.tests)]
    if not mods:
        raise ValueError(f"arquivo não pertence a módulo ou teste no manifesto: {file}")
    data = {"path":file, "declared":[{"module":m.name, "map":man.header(m), "entry":m.entry,
                                      "tests":list(m.tests), "public":sorted(m.public),
                                      "caveat":m.caveat} for m in mods],
            "references":[]}
    plain = line is None and symbol is None
    if plain and len(mods) == 1:
        return data
    if line is not None and symbol is not None:
        raise ValueError("informe apenas --line ou --symbol")
    raw = path.read_text(encoding="utf-8-sig")
    lines = raw.split("\n")
    if line is not None and not 1 <= line <= len(lines) - (lines[-1] == ""):
        raise ValueError(f"linha fora do arquivo: {line}")
    try:
        entries = list(sites(ast.parse(raw, filename=file)))
    except (SyntaxError, RecursionError) as exc:
        raise ValueError(f"não foi possível analisar {file}: {exc}") from exc
    target = None if plain else choose(entries, line, symbol)
    if plain:
        # Consultar só o contrato continua sem criar um índice local.
        from .index import analyze_source
        record = analyze_source(file, raw)
        record["is_test"] = True
        data["focus"] = _focus(man, {file:record}, file, None, lines)
        return data
    number = line if line is not None else target.line
    data["target"] = dict(line=number, symbol=target.name if target else None,
                          snippet=snippet(lines, number))
    if target:
        data["target"].update(scope=target.scope, selector=target.selector, start=target.line, end=target.end)
        # Show the branch itself before suggesting links. Keep a bounded window for long branches.
        if target.selector:
            stop = min(target.end, number + 8)
            data["target"]["excerpt"] = [snippet(lines, n) for n in range(number + 1, stop + 1)]
        with local_cache(man, defer=True) as cache:
            index = collect(man, cache=cache)
            focus = _focus(man, index, file, target, lines)
            if focus:
                data["focus"] = focus
                return data
            data["references"], ignored, data["target"]["public"] = references(
                man, file, mods, target, entries, lines, index)
            data["similar"] = analogues(man, file, target, index)
            if not target.selector and any(s.selector and s.scope==target.scope for s in entries):
                data["dispatcher"] = True
        if ignored:
            data["skipped"] = ignored
    if not any(r["kind"] == "test" and "via" not in r for r in data["references"]):
        data["uncertain"] = "Vínculo direto com teste indeterminado."
    return data


def render(data, *, full=False):
    result = []
    if full or (not data.get("target") and len(data["declared"])==1):
        result.append("\n\n".join(m["map"] for m in data["declared"]))
    if focus := data.get("focus"):
        label = data.get("target", {}).get("symbol")
        title = f"{data['path']} · {label}" if label else data["path"]
        names = focus["modules"]
        result.append(title + (" · " + ", ".join(names) if names else ""))
        cases = focus["cases"]
        shown = cases if full else cases[:5]
        for row in shown:
            detail = row.get("decision")
            if row.get("pending"):
                detail = "Pendente · " + " | ".join(row["pending"])
            if not detail:
                detail = row["symbol"]
                if row["calls"]:
                    detail += " · " + ", ".join(row["calls"] if full else row["calls"][:2])
            result.append(f"L{row['line']} · {detail}")
        if len(shown) < len(cases):
            result.append(f"Mais {len(cases)-len(shown)} em --full.")
        return "\n".join(result)
    if not full and len(data["declared"])>1:
        result.append(f"{len(data['declared'])} módulos declaram este teste. Mapas em --full.")
    if t := data.get("target"):
        result.append(f"Observado em {data['path']}:{t['line']} · {t['symbol'] or 'trecho'} · {t['snippet']}")
        if not full and len(data["declared"])==1 and (warning := data["declared"][0].get("caveat")):
            result.append(f"Atenção · {warning}")
        for number, text in enumerate(t.get("excerpt", ()), t["line"]+1):
            result.append(f"  L{number} · {text}")
        if t.get("public"):
            result.append("Entrada pública relacionada · " + ", ".join(t["public"]))
        for ref in data["references"]:
            label = {"operation":"Operação candidata", "test":"Teste candidato", "call":"Chamada"}[ref["kind"]]
            result.append(f"{label} · {ref['path']}:{ref['line']} · {ref['symbol']} · {ref['reason']}")
            result.append(f"  L{ref['snippet_line']} · {ref['snippet']}")
            if "decision" in ref:
                result.append(f"  Decisão anotada · {ref['decision']}")
            if "pending" in ref:
                result.append("  Decisão pendente · " + " | ".join(ref["pending"]))
        seen = {(r["path"], r["snippet_line"]) for r in data["references"]}
        nearby = data.get("similar", ())
        if not full:
            nearby = () if data.get("dispatcher") else nearby[:1]
        for ref in nearby:
            if (ref["path"], ref["snippet_line"]) not in seen:
                result.append(f"Operação semelhante · {ref['path']}:{ref['snippet_line']} · "
                              f"{ref['symbol']} · {ref['reason']}")
                result.append(f"  {ref['snippet']}")
        if "uncertain" in data:
            result.append(data["uncertain"])
        if "skipped" in data:
            result.append(f"Análise parcial. Arquivos não lidos ou inválidos: {data['skipped']}.")
    return "\n".join(result)
