"""Size pressure in sources recognized by the portable index."""
from .manifest import confined, load
from .rules import LIMIT, WARNING


def _exclusions(root):
    # A portable project may use architecture.json for another purpose.
    # Only a valid Baliza manifest grants size exceptions by path.
    try:
        file = confined(root, "architecture.json")
        if file.is_file() and file.stat().st_size <= 2 * 1024 * 1024:
            return load(root).exclude
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return {}


def _largest(symbols):
    """Up to three investigation points. Length does not prove independence."""
    ranked = sorted(symbols, key=lambda s: (s["line"] - s["end"], s["line"], s["name"]))
    names = []
    for symbol in ranked:
        name = symbol["name"]
        if name not in names and len(name) <= 80:
            names.append(name)
            if len(names) == 3:
                break
    return names


def audit(project, *, paths=None):
    """Include legacy code. Baseline comparison belongs to the incremental check."""
    selected = project.records if paths is None else project.records.keys() & paths
    rows = []
    excluded = None
    for path in selected:
        count = len(project.files[path].splitlines())
        if count < WARNING:
            continue
        if excluded is None:
            excluded = _exclusions(project.root)
        if path in excluded:
            continue
        rows.append(dict(path=path, lines=count, level="error" if count > LIMIT else "warning",
                         symbols=_largest(project.records[path]["symbols"])))
    return sorted(rows, key=lambda row: (-row["lines"], row["path"]))


def describe(row):
    size = f"{row['lines']} lines"
    if row["level"] == "error":
        note = f"{size} (over the {LIMIT}-line limit). Separate responsibilities and test the split."
    else:
        note = f"{size} in a file with a {LIMIT}-line limit. Consider splitting it by responsibility."
    if row["symbols"]:
        note += " Review " + ", ".join(row["symbols"]) + "."
    return note


def findings(rows, previous, *, editing):
    for row in rows:
        path = row["path"]
        original = previous.get(path)
        old = len(original.decode("utf-8-sig", errors="replace").splitlines()) if original else 0
        if editing and old >= row["lines"]:
            continue
        if row["level"] == "warning":
            severity, rule = "aviso", "tamanho"
        elif old >= row["lines"]:
    # Partial gains remain visible in the report without blocking the hook.
            severity, rule = "dívida", "legado_pendente"
        else:
            severity = "erro"
            rule = "legado_desmembrar" if old > LIMIT else "teto_linhas"
        yield dict(severity=severity, rule=rule, path=path, note=describe(row))
