"""Observable responsibilities in the index without inferring business intent."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import PurePosixPath
import re

from .frameworks import _Source
from .languages import LANGUAGES, _tokens
from .manifest import confined, load
from .portable import _TEST


def _ref(kind, path, line, name):
    return dict(kind=kind, path=path, line=line, name=name)


def _module(project, path):
    """The portable index requires no manifest. Accept only one already validated at this root."""
    if not path.endswith(".py"):
        return None
    if not hasattr(project, "_declared_areas"):
        areas = {}
        try:
            file = confined(project.root, "architecture.json")
            if file.is_file() and file.stat().st_size <= 2 * 1024 * 1024:
                areas = {m.root: m for m in load(project.root).modules.values()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            pass
        project._declared_areas = areas
    for parent in PurePosixPath(path).parents:
        if module := project._declared_areas.get(str(parent)):
            return module
    return None


def _names(names, *, language="pt"):
    first = list(dict.fromkeys(name for name in names if name and name != "<arquivo>"))[:2]
    return (" and " if language == "en" else " e ").join(first)


def _short(value, size):
    text = " ".join(value.split())
    return text if len(text) <= size else text[:size-1] + "…"


def describe(project, path, *, language="pt"):
    """Per-file summary. Each piece of evidence points to its declaration or use."""
    record = project.records[path]
    module = _module(project, path)
    callers = [row for row in project.incoming.get(path, ()) if row["path"] != path]
    users = [r for r in callers if not _TEST.search(r["path"])]
    tests = [r for r in callers if _TEST.search(r["path"])]
    deps = [r for r in project.outgoing.get(path, ()) if r["path"] != path]
    symbols = record["symbols"]
    direct = {s["name"] for s in symbols if (path, s["name"]) in project.contracts}
    described = Counter(name for _, name in {((r["path"], r["name"]), r["target"]) for r in users
                                              if (r["path"], r["name"]) in project.contracts})
    usage = Counter(name for _, name in {(r["path"], r["target"]) for r in users})
    tested = {r["target"] for r in tests}
    # Prefer functions with direct contracts, then those called by the most files.
    def priority(symbol):
        name = symbol["name"]
        return (name in direct, described[name], usage[name], name in tested, symbol["kind"] in {"function", "component"},
                not name.startswith("_"), -symbol["line"])

    owner = max(symbols, key=priority, default=None)
    focus = owner["name"] if owner else ""
    users.sort(key=lambda r: (r["target"] != focus, r["path"], r["line"]))
    tests.sort(key=lambda r: (r["target"] != focus, r["path"], r["line"]))
    deps.sort(key=lambda r: (r["caller"] != focus, r["call_line"], r["name"]))
    bindings = {}
    # Indirect contract evidence belongs to the caller, not the called file.
    for name in sorted(direct, key=lambda n: (n != focus, n)):
        for task, row in project.contracts[path, name].items():
            bindings[task] = _ref("contract", row["path"], row["line"], task)
    for caller in dict.fromkeys((r["path"], r["name"]) for r in users):
        for task, row in project.contracts.get(caller, {}).items():
            bindings.setdefault(task, _ref("caller_contract", row["path"], row["line"], task))
    refs = {}
    if module:
        refs["module"] = _ref("module", module.entry, 1, module.name)
    if owner:
        refs["definition"] = _ref("definition", path, owner["line"], focus)
    if bindings:
        refs["contract"] = next(iter(bindings.values()))
    if record["routes"]:
        route = record["routes"][0]
        refs["route"] = _ref("route", path, route["line"], route["method"]+" "+route["route"])
    if users:
        r = users[0]
        refs["consumer"] = _ref("consumer", r["path"], r["line"], r["name"])
    if deps:
        r = deps[0]
        refs["dependency"] = _ref("dependency", r["path"], r["line"], r["name"])
    if tests:
        r = tests[0]
        refs["test"] = _ref("test", r["path"], r["line"], r["name"])

    functions = _names((r["name"] for r in deps), language=language)
    consumers = _names((r["name"] for r in users if r["target"] == focus), language=language)
    english = language == "en"
    if module:
        summary = f"{'Module' if english else 'Módulo'} {module.name} · {module.responsibility}"
    elif _TEST.search(path):
        summary = (f"Tests call {functions}." if english else f"Testes com chamadas a {functions}.") if functions else ("Test file." if english else "Arquivo de testes.")
    elif direct:
        summary = (f"{focus} is linked to task {refs['contract']['name']}." if english else
                   f"{focus} está ligado à tarefa {refs['contract']['name']}.")
    elif "route" in refs:
        summary = f"{'Route' if english else 'Rota'} {refs['route']['name']}."
    elif consumers:
        summary = f"{focus} {'is called by' if english else 'recebe chamadas de'} {consumers}."
    elif focus and usage[focus]:
        summary = (f"{focus} is called by {usage[focus]} file(s)." if english else
                   f"{focus} recebe chamadas de {usage[focus]} arquivo(s).")
    elif functions:
        summary = f"{'Calls' if english else 'Contém chamadas a'} {functions}."
    elif focus:
        summary = f"{'Defines' if english else 'Define'} {focus}."
    else:
        summary = f"{'Source' if english else 'Fonte'} {project.language(path)}."
    focused = _names((r["name"] for r in deps if r["caller"] == focus), language=language)
    if focused and (direct or "route" in refs or consumers) and len(summary) < 112 and not module:
        summary += f" {'Calls' if english else 'Chama'} {focused}."
    signals = dict(owner=focus or None, consumers=len({r["path"] for r in users}),
                   tests=len({r["path"] for r in tests}), dependencies=len({r["path"] for r in deps}),
                   routes=len(record["routes"]), contracts=len(bindings),
                   module=module.name if module else None)
    return dict(summary=_short(summary, 164), evidence=list(refs.values()), signals=signals)


_SCRIPT = (".js", ".ts", ".jsx", ".tsx", ".mts", ".cts", ".mjs", ".cjs")
_CLIENT = re.compile(r"""^\s*["']use client["'](?:\s*;|\s*\n)""")
_GENERATED = re.compile(r"@generated\b|code generated\b|do not edit\b|não edite\b", re.I)
# Only direct comparisons between named quantities and a positive threshold.
_CANDIDATE = re.compile(r"[\w$]\s*[-+*/]\s*[\w$]+\s*[<>]=?\s*\d")
_NAME = re.compile(r"[a-zA-Z_$][\w$]{2,40}")
_WRITE = {"create", "createMany", "update", "updateMany", "upsert", "delete", "deleteMany"}


def facts(path, text):
    """Local lexical signals reusable in the incremental index."""
    if (not path.endswith(_SCRIPT) or path.endswith(".d.ts") or _TEST.search(path) or len(text) > 256 * 1024
            or _GENERATED.search(text[:1024])):
        return {}
    client = "use client" in text[:4096] and _CLIENT.match(_Source(text[:4096]).text)
    ui = bool(client or path.endswith((".jsx", ".tsx")))
    if not _CANDIDATE.search(text) and not (client and "prisma" in text):
        return {}
    tokens = list(_tokens(text, LANGUAGES[PurePosixPath(path).suffix], 1))
    words = [word for word, _ in tokens] + [""] * 14
    guards = {}
    data = {}
    for index, (word, line) in enumerate(tokens):
        if (client and word == "prisma" and words[index-1] not in {".", "?."}
                and words[index+1] == "." and _NAME.fullmatch(words[index+2])
                and words[index+3] == "." and words[index+4] in _WRITE and words[index+5] == "("):
            data.setdefault("write", dict(name="".join(words[index:index+5]), line=line))
        if word == "if" and words[index+1] == "(":
            start = index + 2
        elif word in ("const", "let") and words[index+2] == "=":
            start = index + 3
        elif word == "return" and words[index+1] and tokens[index+1][1] == line:
            start = index + 1
        else:
            continue
        first, op, second, cmp = words[start:start+4]
        if (op not in {"+", "-", "*", "/"} or cmp not in {"<", ">"} or first == second
                or not _NAME.fullmatch(first) or not _NAME.fullmatch(second)):
            continue
        pos = start + 4 + int(words[start+4] == "=")
        end = pos + (3 if words[pos+1] == "." else 1)
        threshold = "".join(words[pos:end])
        if not re.fullmatch(r"\d{1,6}(?:\.\d{1,6})?", threshold) or not float(threshold):
            continue
        asi = words[end] in {"const", "let", "if", "return"} and tokens[end][1] > tokens[end-1][1]
        complete = words[end] == ")" if word == "if" else words[end] in {";", "", "}"} or asi
        if not complete:
            continue
        condition = " ".join((first, op, second, "".join(words[start+3:pos]), threshold))
        guards.setdefault(condition, line)
        if len(guards) == 24:
            break
    if guards:
        data.update(guards=guards, ui=ui)
    return data


def _row(rule, path, line, note, related, identity, confidence="high"):
    key = sha256("\0".join((rule, path, *identity)).encode()).hexdigest()
    return dict(rule=rule, path=path, line=line, note=note, related=related, key=key, confidence=confidence)


def _concentration(project, path):
    # One contract can have many actions. Count only distinct task groups.
    groups = {}
    for s in project.records[path]["symbols"]:
        name = s["name"]
        for task, row in project.contracts.get((path, name), {}).items():
            groups.setdefault(task.rsplit(".", 1)[0], _ref("contract", row["path"], row["line"], name))
    if len(groups) >= 3 and len({r["name"] for r in groups.values()}) >= 3:
        related = [groups[k] for k in sorted(groups)[:3]]
        line = min(s["line"] for s in project.records[path]["symbols"] if (path, s["name"]) in project.contracts)
        note = f"Ações de {len(groups)} módulos Sema no mesmo arquivo. Revise a divisão por tarefa."
        return _row("responsabilidades_concentradas", path, line, note, related, sorted(groups), "medium")


def audit(project):
    """Find overlap between layers without inferring responsibilities from names alone."""
    rows, views, services = [], [], defaultdict(list)
    for path, record in project.records.items():
        if _TEST.search(path):
            continue
        if issue := _concentration(project, path):
            rows.append(issue)
        local = record.get("responsibilities")
        if local is None:
            local = facts(path, project.files[path])
        if write := local.get("write"):
            for entry in record["imports"]:
                if "prisma" in entry["names"] and "prisma" in entry["source"].lower():
                    note = f"Cliente chama {write['name']}. Revise a fronteira de persistência."
                    related = [_ref("import", path, entry["line"], "prisma")]
                    rows.append(_row("persistencia_na_interface", path, write["line"], note, related, [write["name"]]))
                    break
        guards = local.get("guards")
        if not guards:
            continue
        if local["ui"]:
            views.append((path, guards))
            continue
        used = {r["target"] for r in project.incoming.get(path, ())
                if r["path"] != path and not _TEST.search(r["path"])}
        for condition, line in guards.items():
            owners = [s for s in record["symbols"] if s["line"] <= line <= s["end"]
                      and s["name"] in used and s["kind"] in {"function", "method"}]
            if len(owners) == 1:
                services[condition].append(_ref("definition", path, line, owners[0]["name"]))
    for path, guards in views:
        for condition, line in guards.items():
            matches = services.get(condition, ())
            if len(matches) == 1:
                service = matches[0]
                note = f"A comparação {condition} também aparece em {service['name']}. Avalie compartilhar a regra."
                rows.append(_row("regra_repetida_na_interface", path, line, note, matches,
                                 [condition, service["path"], service["name"]]))
                break
    return sorted(rows, key=lambda row: (row["confidence"], row["path"], row["line"]))
