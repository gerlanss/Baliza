"""Plan and apply one module declaration without guessing its implementation."""
import ast
from dataclasses import replace
from difflib import unified_diff
from hashlib import sha256
import keyword
import json
import re
from pathlib import PureWindowsPath

from .install import parse, safe, transaction
from .manifest import END, START, Module, VALID_ID, line, with_header
from .rules import exports_defined


def append_module(blob, row):
    """Splice the declaration into the top-level array, keeping other formatting."""
    data = parse(blob)
    text = blob.decode("utf-8")
    decoder = json.JSONDecoder()
    pos = text.index("{") + 1
    for _ in data:
        pos = text.index('"', pos)
        key, pos = decoder.raw_decode(text, pos)
        pos = text.index(":", pos) + 1
        pos += len(text[pos:]) - len(text[pos:].lstrip())
        value, end = decoder.raw_decode(text, pos)
        if key == "modules":
            before = text[:end-1].rstrip()
            indent = re.match(r"[ \t]*", text[:pos].split("\n")[-1])[0]
            newline = "\r\n" if "\r\n" in text else "\n"
            block = json.dumps(row, ensure_ascii=False, indent=2)
            addition = "".join(newline + indent + "  " + s for s in block.splitlines())
            result = before + ("," if value else "") + addition + newline + indent + text[end-1:]
            data["modules"].append(row)
            if parse(result) != data:
                raise ValueError("could not preserve the manifest")
            return result.encode("utf-8")
        pos = end
    raise ValueError("missing modules")


def mapped_entry(original, header, path, previous=()):
    """A marker inside a string or around code must never replace manual Python."""
    text = original.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    if START in text:
        old_map = text[text.index(START):text.find(END) + len(END)].replace("\r\n", "\n")
        if old_map not in (header, *previous):
            raise ValueError(f"map differs in {path}; review the generated section before creating the module")
    updated = with_header(text, header.replace("\n", newline))
    if newline == "\r\n":
        updated = updated.replace("\r\n", "\n").replace("\n", "\r\n")
    normalized = updated.replace("\r\n", "\n")
    if with_header(normalized, header) != normalized:
        raise ValueError(f"invalid map in {path}")
    try:
        tree = ast.parse(text, filename=path)
        if ast.dump(tree) != ast.dump(ast.parse(updated, filename=path)):
            raise ValueError(f"map conflicts with code in {path}")
    except SyntaxError as exc:
        raise ValueError(f"invalid Python entry in {path}:{exc.lineno}") from exc
    codec = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
    return updated.encode(codec), exports_defined(tree)


def create(man, name, *, responsibility, public, tests, depends=(), caveat="", apply=False):
    if (not VALID_ID.fullmatch(name) or keyword.iskeyword(name)
            or PureWindowsPath(name).is_reserved() or name in man.modules):
        raise ValueError(f"invalid or already declared module name: {name}")
    if any(m.root.split("/")[0].casefold() == name for m in man.modules.values()):
        raise ValueError("the directory already belongs to a module")
    if not public or not all(VALID_ID.fullmatch(s) and not keyword.iskeyword(s) for s in public):
        raise ValueError("provide the entry's public names")
    if not tests or not all(man.path(p).exists() for p in tests):
        raise ValueError("specify existing tests with --tests")
    if len(set(depends)) != len(depends) or not set(depends).issubset(man.modules):
        raise ValueError("duplicate or undeclared dependency")
    entry = f"{name}/__init__.py"
    mod = Module(name, name, entry, frozenset(public), tuple(depends), tuple(tests),
                 line(responsibility), line(caveat) if caveat else "")
    candidate = replace(man, modules={**man.modules, name: mod})
    manifest_path = "architecture.json"
    manifest_blob = man.path(manifest_path).read_bytes()
    if sha256(manifest_blob).hexdigest() != man.sha256:
        raise ValueError("the manifest changed during preparation")
    row = dict(name=name, root=name, entry=entry, public=sorted(mod.public),
               depends=list(depends), tests=list(tests),
               responsibility=mod.responsibility, caveat=mod.caveat)

    before, changes = {}, {}
    for key in (name, *depends):
        current = candidate.modules[key]
        path = safe(man.workspace, current.entry)
        original = path.read_bytes() if path.exists() else None
        if key != name and original is None:
            raise ValueError(f"missing entry: {current.entry}")
        previous = (tuple(man.header(current, language=lang) for lang in ("en", "pt"))
                    if key != name else ())
        after, defined = mapped_entry(original or b"", candidate.header(current), current.entry, previous)
        if key == name:
            pending = sorted(mod.public - defined)
        if after != original:
            before[current.entry] = original
            changes[current.entry] = after
    before[manifest_path] = manifest_blob
    changes[manifest_path] = append_module(manifest_blob, row)
    preview = "".join("".join(unified_diff(
        (before[p] or b"").decode("utf-8").splitlines(True),
        content.decode("utf-8").splitlines(True),
        fromfile="a/" + p if before[p] is not None else "/dev/null", tofile="b/" + p,
    )) for p, content in changes.items())
    if apply:
        for p, old in before.items():
            path = safe(man.workspace, p)
            if (path.read_bytes() if path.exists() else None) != old:
                raise ValueError(f"{p} changed during preparation; create a new preview")
        folder = man.path(name)
        existed = folder.exists()
        try:
            transaction(man.workspace, changes)
        except OSError:
            if not existed and folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
            raise
    return {"action": "created" if apply else "plan", "module": name, "files": list(changes),
            "pending_exports": pending, "diff": preview}
