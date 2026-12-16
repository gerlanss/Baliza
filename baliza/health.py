"""On-demand static diagnosis. It is not an approval criterion."""
from collections import defaultdict
import ast
import os

from .git_scope import before_many, git
from .index import analyze_source, fingerprints
from .rules import dotted


def _changes(root, base):
    # Do not attribute changes in an example's containing repository to the project.
    if not base or not (root / ".git").exists():
        return {}, None
    try:
        ref = git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode().strip()
        # Removal also affects consumers. Renaming does not prove continuity.
        diff = git(root, "diff", "--no-renames", "--name-status", "-z", ref, "--")
        fields = diff.split(b"\0")
        changed = {os.fsdecode(p): status for status, p in zip(fields[::2], fields[1::2])
                   if p.endswith(b".py")}
        new = git(root, "ls-files", "--others", "--exclude-standard", "-z")
        changed.update({os.fsdecode(p): b"A" for p in new.split(b"\0") if p.endswith(b".py")})
        return changed, ref
    except (OSError, ValueError):
        return {}, None


def _unique_functions(ops):
    """A redefinition makes name matching ambiguous."""
    found = {}
    for op in ops:
        if op["kind"] == "function":
            name = op["scope"]
            found[name] = None if name in found else op
    return {k: v for k, v in found.items() if v}


def _public(mod, index):
    entry = index.get(mod.entry, {})
    bindings = entry.get("bindings", {})
    return {bindings.get(name, f"{dotted(mod.entry)}.{name}") for name in mod.public}


def _size(op):
    return op["end"] - op["line"] + 1


def _functions(man, index, previous, groups):
    public = {name: _public(m, index) for name, m in man.modules.items()}
    guards = defaultdict(dict)
    fields = defaultdict(set)
    for path, file in sorted(index.items()):
        if file["error"]:
            groups["skipped"].append(dict(path=path, reason="arquivo não analisável"))
            continue
        if file["is_test"] or not file["module"]:
            continue
        ops = file["ops"]
        current = _unique_functions(ops)
        prior = previous.get(path)
        old = _unique_functions(prior["ops"]) if prior else {}
        for op in ops:
            if op["kind"] == "class":
                continue
            name = op["scope"]
            # The same if can appear in the function body and an action branch.
            # Attribute each occurrence to the most specific operation.
            for guard in op["guards"]:
                # Calling the same validator reuses its rule. Compare predicates only.
                signature = op.get("signatures", {}).get(guard["key"])
                if not signature or not guard["key"].startswith("field:"):
                    continue
                fields[signature].add(guard["key"].removeprefix("field:"))
                sites = guards[signature]
                key = (path, guard["line"])
                if key not in sites or op["line"] > sites[key]["line"]:
                    sites[key] = op
            if op["kind"] != "function":
                continue
            row = dict(path=path, line=op["line"], symbol=name, lines=_size(op),
                       decisions=op["complexity"] - 1,
                       public=f"{dotted(path)}.{name}" in public[file["module"]])
            if row["decisions"]:
                groups["concentration"].append(row)
            if name in current and name in old:
                lines = row["lines"] - _size(old[name])
                decisions = op["complexity"] - old[name]["complexity"]
                if lines > 0 or decisions > 0:
                    groups["growth"].append(dict(row, delta_lines=lines, delta_decisions=decisions))
    for signature, sites in guards.items():
        distinct = {}
        for (path, line), op in sorted(sites.items()):
            distinct.setdefault((path, op["line"]), dict(path=path, line=line,
                symbol=op["symbol"] if op["kind"] == "action" else op["scope"]))
        if len(distinct) > 1:
            groups["repeated_guards"].append(dict(count=len(distinct), fields=sorted(fields[signature])[:3],
                                                   examples=list(distinct.values())[:3]))
    groups["concentration"].sort(key=lambda r: (-r["decisions"], -r["lines"]))
    groups["growth"].sort(key=lambda r: (not r["public"], -r["delta_decisions"], -r["delta_lines"]))
    groups["repeated_guards"].sort(key=lambda r: -r["count"])


def _dependents(module, incoming):
    reached = {module}
    pending = [module]
    while pending:
        for other in incoming[pending.pop()]:
            if other not in reached:
                pending.append(other)
                reached.add(other)
    return sorted(reached - {module})


def _modules(man, index, changed, groups, limit):
    roots = {dotted(m.root): m for m in man.modules.values()}
    ports = {dotted(m.entry) for m in man.modules.values()}
    ports.update(f"{dotted(m.entry)}.{name}" for m in man.modules.values() for name in m.public)
    incoming, outgoing = defaultdict(set), defaultdict(set)
    for path, file in sorted(index.items()):
        source = file["module"]
        for target in sorted(set(file["imports"])):
            prefix = target
            while prefix and prefix not in roots:
                prefix = prefix.rpartition(".")[0]
            if not prefix:
                continue
            mod = roots[prefix]
            if file["is_test"]:
                if target not in ports:
                    groups["private_tests"].append(dict(path=path, module=mod.name, imported=target))
            elif source and source != mod.name:
                incoming[mod.name].add(source)
                outgoing[source].add(mod.name)

    touched = defaultdict(list)
    for path in sorted(changed.keys() - man.exclude.keys()):
        if path in index:
            if not index[path]["is_test"] and index[path]["module"]:
                touched[index[path]["module"]].append(path)
        elif changed[path] == b"D" and (mod := man.match(path)) and not any(
                path == t or path.startswith(t + "/") for m in man.modules.values() for t in m.tests):
            touched[mod.name].append(path)
    for name, mod in sorted(man.modules.items()):
        if incoming[name] or outgoing[name] or mod.calls:
            groups["coupling"].append(dict(
                module=name, path=mod.entry, imports=sorted(outgoing[name])[:limit],
                outgoing=len(outgoing[name]), incoming=len(incoming[name]), declared=len(mod.calls)))
        if touched[name]:
            others = _dependents(name, incoming)
            groups["impact"].append(dict(module=name, changes=touched[name][:limit],
                files=len(touched[name]), count=len(others), dependents=others[:limit]))
    groups["impact"].sort(key=lambda r: (-r["count"], -r["files"]))
    groups["coupling"].sort(key=lambda r: (-r["outgoing"], -r["incoming"], -r["declared"]))


LABELS = {
    "growth": "Function growth (public functions first)",
    "impact": "Possible impact of changes through direct and indirect imports",
    "concentration": "Functions with the most decisions",
    "coupling": "Module dependencies",
    "repeated_guards": "Possible repeated validations with identical conditions",
    "private_tests": "Tests importing internal details",
    "performance": "Queries to review",
    "test_gaps": "Possible test gaps",
    "skipped": "Partial analysis",
}


def _comparison(man, index, changed, ref, skipped, *, bodies=False):
    previous = {}
    paths = [p for p, status in changed.items() if status == b"M" and p in index
             and not index[p]["is_test"] and not index[p]["error"]]
    originals = before_many(man.workspace, ref, paths)
    for path, status in sorted(changed.items()):
        if path not in index or index[path]["is_test"] or index[path]["error"]:
            continue
        if status == b"A":
            previous[path] = None
            continue
        if status != b"M":
            continue
        try:
            raw = originals[path]
            if raw is None:
                raise ValueError("base indisponível")
            old = analyze_source(path, raw.decode("utf-8-sig"), fingerprint=bodies)
            if old["error"]:
                raise ValueError("fonte anterior inválida")
            if bodies:
                tree = ast.parse(man.path(path).read_text(encoding="utf-8-sig"), filename=path)
                fingerprints(index[path], tree)
            previous[path] = old
        except (OSError, ValueError, SyntaxError, RecursionError):
            item = dict(path=path, reason="base não analisável")
            if item not in skipped:
                skipped.append(item)
    return previous


def health(man, index, *, base="HEAD", limit=10, tests=False, changed_only=False):
    if limit < 1:
        raise ValueError("limit must be positive")
    changed, ref = _changes(man.workspace, base)
    groups = {key: [] for key in LABELS if key != "test_gaps"}
    if tests:
        groups = {"test_gaps": [], "skipped": [
            dict(path=p, reason="arquivo não analisável") for p,r in index.items() if r["error"]]}
    prior = _comparison(man, index, changed, ref, groups["skipped"], bodies=tests) if changed_only or not tests else {}
    if not tests:
        _functions(man, index, prior, groups)
        _modules(man, index, changed, groups, limit)
    previous = prior if changed_only else None
    if changed_only:
        if not tests:
            touched = {m.name for p in changed if (m:=man.match(p))}
            for key in ("concentration","private_tests"):
                groups[key] = [r for r in groups[key] if r["path"] in changed]
            groups["coupling"] = [r for r in groups["coupling"] if r["module"] in touched]
            groups["repeated_guards"] = [r for r in groups["repeated_guards"]
                                        if any(e["path"] in changed for e in r["examples"])]
    if tests:
        from .gaps import analyze
        groups["test_gaps"] = analyze(man, index, previous=previous) if previous != {} else []
    else:
        from .performance import analyze
        groups["performance"] = analyze(man, index, previous=previous)
    note = "Static analysis. Similarity and imports are hints, not proof of execution."
    if tests:
        note = "Static scenario hints to review. No tests were executed and coverage was not measured."
        if not groups["test_gaps"] and (ref or not changed_only):
            note += " No candidates found."
    if changed_only and not ref:
        note = "Git comparison unavailable. Changes could not be evaluated."
    elif not ref and not tests:
        reason = "unavailable" if base else "disabled"
        note += f" Git comparison {reason}. Growth and change impact were not evaluated."
    return dict(base=base, revision=ref, limit=limit, note=note,
                totals={k: len(rows) for k, rows in groups.items()},
                **{k: rows[:limit] for k, rows in groups.items()})


def _location(row):
    return f"{row['path']}:{row['line']} · {row['symbol']}"


def _describe(key, row):
    if key == "performance":
        return f"{_location(row)} · {row['note']}"
    if key in ("concentration", "growth"):
        desc = _location(row) + (" (public)" if row["public"] else "")
        if key == "growth":
            return f"{desc} · decisions {row['delta_decisions']:+d} · lines {row['delta_lines']:+d}"
        return f"{desc} · decisions {row['decisions']} · lines {row['lines']}"
    if key == "impact":
        return (f"{row['module']} · files {row['files']} ({', '.join(row['changes'])}) · "
                f"dependents {row['count']} ({', '.join(row['dependents']) or '—'})")
    if key == "coupling":
        deps = " (" + ", ".join(row["imports"]) + ")" if row["imports"] else ""
        return (f"{row['module']} ({row['path']}) · observed dependencies {row['outgoing']}{deps} · "
                f"allowed {row['declared']} · direct dependents {row['incoming']}")
    if key == "repeated_guards":
        locations = " / ".join(map(_location, row["examples"]))
        return f"{', '.join(row['fields'])} · {row['count']} operations · {locations}"
    if key == "private_tests":
        return f"{row['path']} · {row['imported']} ({row['module']})"
    reason = {"arquivo não analisável": "source cannot be analyzed",
              "base não analisável": "baseline cannot be analyzed"}.get(row["reason"], row["reason"])
    return f"{row['path']} · {reason}"


def render(data):
    lines = [data["note"]]
    if data["revision"]:
        lines.append(f"Git baseline · {data['base']} ({data['revision'][:12]})")
    for key, label in LABELS.items():
        if rows := data.get(key):
            lines.append(f"{label} · {len(rows)} of {data['totals'][key]}")
            if key == "test_gaps":
                from .gaps import render as render_gaps
                lines.append(render_gaps(rows))
                continue
            lines.extend("  " + _describe(key, row) for row in rows)
    return "\n".join(lines)
