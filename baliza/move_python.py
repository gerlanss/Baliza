"""Plan Python import changes in a snapshot without loading modules."""
import ast
from dataclasses import dataclass, field
import keyword
from pathlib import PurePosixPath
import posixpath
import re
import sys
from unicodedata import normalize

from .code_docs import _GENERATED
from .import_forms import dynamics, name_of, package_target
from .portable import _TEST


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _stem(path):
    return path[:-3].removesuffix("/__init__")


def _identifier(name):
    return (name.isidentifier() and not keyword.iskeyword(name)
            and normalize("NFKC", name) == name and not name.startswith("__"))


def _empty_package(text):
    """Accept comments, docstrings or pass without bindings that hide submodules."""
    return all(isinstance(node, ast.Pass) or isinstance(node, ast.Expr)
               and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
               for node in ast.parse(text.removeprefix("\ufeff")).body)


@dataclass
class _Plan:
    before: set[str]
    after: set[str]
    moves: dict[str, str]
    old_names: set[str]
    uncertain: set[str]
    empty: dict[str, bool] = field(default_factory=dict)


def _names(paths):
    names = {_stem(p).replace("/", ".") for p in paths}
    return names | {name.removeprefix("src.") for name in names}


def _layout(project, moves):
    before = {p for p in project.records if p.endswith(".py")}
    after = before - moves.keys()
    occupied = {p.casefold() for p in project.files}
    _check(not project.skipped, "Incomplete index for moving Python sources.")
    for path, target in moves.items():
        old, new = PurePosixPath(path), PurePosixPath(target)
        _check(path in before and str(old) == path and str(new) == target
               and old.name == new.name and old.parent in new.parent.parents
               and all(_identifier(part) for part in (*new.parent.parts, new.stem))
               and (old.parent.parts and str(old.parent) != "src" or old.stem not in sys.stdlib_module_names)
               and not _TEST.search(path), f"Invalid Python move in {path}.")
        _check(target.casefold() not in occupied, f"Destination already occupied at {target}.")
        occupied.add(target.casefold())
        for parent in old.parents:
            if parent.parts and str(parent) != "src":
                _check(f"{parent}/__init__.py" in before, f"Uncertain Python package at {parent}.")
        for folder in new.parents:
            if folder == old.parent:
                break
            init = f"{folder}/__init__.py"
            _check((folder.parent.parts and str(folder.parent) != "src"
                    or folder.name not in sys.stdlib_module_names)
                   and f"{folder}.py".casefold() not in occupied
                   and not project.files.get(init, "").strip(),
                   f"Ambiguous new Python package at {folder}.")
            after.add(init)
        after.add(target)
    for paths, names in ((before, moves), (after, moves.values())):
        for path in names:
            _check(_module(paths, _stem(path)) == path, f"Ambiguous Python module at {path}.")
    names = _names(moves)
    packages = _names(p for p in after-before if p.endswith("/__init__.py"))
    uncertain = {name.casefold() for name in packages | names}
    uncertain.update(name.split(".")[-1].casefold() for name in names)
    return _Plan(before, after, moves, names, uncertain)


@dataclass(frozen=True)
class _Ref:
    path: str | None
    root: str = ""
    child: bool = False


def _module(paths, stem):
    file, package = stem + ".py", stem + "/__init__.py"
    _check(file not in paths or package not in paths, f"File and package share the name {stem}.")
    return file if file in paths else package if package in paths else None


def _resolve(paths, owner, base, name):
    """Distinguish a module attribute from a package submodule."""
    module = base.lstrip(".")
    level = len(base) - len(module)
    stem = module.replace(".", "/")
    if level:
        parents = owner.split("/")[:-1]
        _check(level <= len(parents), f"Relative import outside the package in {owner}.")
        stem = "/".join(parents[:len(parents)+1-level] + ([stem] if stem else []))
    found = []
    for root in ("",) if level else ("", "src/"):
        path = _module(paths, root + stem)
        child = None
        if name and (not path or path.endswith("/__init__.py")):
            child = _module(paths, root + stem + "/" + name)
        if child or path:
            found.append(_Ref(child or path, root, bool(child)))
    _check(len(found) <= 1, f"Multiple Python roots for {base} in {owner}.")
    return found[0] if found else _Ref(None)


def _relative(owner, stem):
    origin = owner.split("/")[:-1]
    target = stem.split("/")
    common = 0
    for left, right in zip(origin, target):
        if left != right:
            break
        common += 1
    _check(common, f"Relative import without a common package in {owner}.")
    return "." * (len(origin)-common+1) + ".".join(target[common:])


def _redirect(project, plan, owner, base, name):
    first = _resolve(plan.before, owner, base, name)
    if first.path is None:
        # A missing import can depend on sys.path or be hidden by the new folder.
        module = base.lstrip(".").casefold()
        _check(not any(module == item or module.startswith(item + ".") for item in plan.uncertain),
               f"Import without an unambiguous root in {owner}.")
    target = plan.moves.get(first.path, first.path)
    current = plan.moves.get(owner, owner)
    relative = base.startswith(".")
    result = base
    if target != first.path or relative and owner != current:
        _check(target and name != "*", f"Import without a unique target in {owner}.")
        stem = _stem(target)
        if first.child:
            # An __init__ with code may expose an attribute named after the file.
            init = posixpath.dirname(first.path) + "/__init__.py"
            if init not in plan.empty:
                plan.empty[init] = _empty_package(project.files.get(init, ""))
            _check(plan.empty[init], f"Ambiguous submodule or package attribute in {owner}.")
            stem = posixpath.dirname(stem)
        result = _relative(current, stem) if relative else stem.removeprefix(first.root).replace("/", ".")
    final = _resolve(plan.after, current, result, name)
    _check(final == _Ref(target, first.root, first.child), f"The target of {base} would change in {owner}.")
    return result


def _guard(path, tree, moved, old_names):
    if moved:
        library = (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                   ast.Assign, ast.AnnAssign, ast.Pass)
        for node in tree.body:
            doc = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
            run = isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call)
            _check(doc or isinstance(node, library) and not run, f"Executable module in {path}.")
    package = posixpath.dirname(path).replace("/", ".")
    _check(not any(dynamics(tree, package)), f"Dynamic loading in {path}.")
    indirect = set(old_names)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            base = ""
            if isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    base = package_target(package, node.level, base) or ""
            for alias in node.names:
                module = base + "." + alias.name if base else alias.name
                local = alias.asname or alias.name.split(".")[0]
                if isinstance(node, ast.Import) and not alias.asname:
                    module = local
                for name in old_names:
                    if name.startswith(module + "."):
                        indirect.add(local + name[len(module):])
    for node in ast.walk(tree):
        if moved and isinstance(node, ast.Name) and node.id in {
                "__file__", "__name__", "__package__", "__spec__", "__loader__", "__cached__"}:
            raise ValueError(f"Module depends on its own location in {path}.")
        if isinstance(node, ast.Name) and node.id == "__import__":
            raise ValueError(f"Dynamic loading in {path}.")
        if isinstance(node, ast.Call):
            func = name_of(node.func) or ""
            method = func.rsplit(".", 1)[-1]
            _check(func not in {"eval", "exec"} and method not in {
                "__import__", "import_module", "run_module", "run_path", "exec_module", "load_module"},
                f"Dynamic loading in {path}.")
            if method in {"patch", "setattr", "getattr"}:
                for arg in node.args[:2]:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        _check(not any(arg.value.startswith(n + ".") or arg.value == n.split(".")[-1]
                                       for n in old_names), f"Dynamic reference in {path}.")
        if isinstance(node, ast.Attribute):
            attr = name_of(node)
            _check(attr not in indirect and attr not in {"sys.path", "sys.modules"},
                   f"Indirect module access in {path}.")


def _rewrite(project, path, tree, text, plan):
    _guard(path, tree, path in plan.moves, plan.old_names)
    edits = []

    def redirect(base, name=None):
        return _redirect(project, plan, path, base, name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                new = redirect(alias.name)
                if new == alias.name:
                    continue
                old = alias.name
                alias.name = new
                if not alias.asname:
                    _check("." not in old, f"Qualified import without alias in {path}.")
                    alias.asname = old
                    new += " as " + old
                edits.append((alias, old, new))
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            targets = {redirect(base, alias.name) for alias in node.names}
            _check(len(targets) == 1, f"Mixed import would require splitting statements in {path}.")
            new = targets.pop()
            if new != base:
                edits.append((node, base, new))
                module = new.lstrip(".")
                node.level, node.module = len(new)-len(module), module or None
    if not edits and path not in plan.moves:
        return text
    _check(not _GENERATED.search(text[:1024]), f"Generated source in {path}.")
    for line in text.split("\n", 2)[:2]:
        cookie = re.match(r"^[ \t]*#.*?coding[:=][ \t]*([-\w.]+)", line)
        _check(not cookie or cookie[1].lower().replace("_", "-") in {"utf-8", "utf8", "utf-8-sig"},
               f"Uncertain encoding in {path}.")
    if not edits:
        return text
    return _patch(path, text, tree, edits)


def _patch(path, text, tree, edits):
    # AST columns count UTF-8 bytes. Replace only the module name,
    # retaining aliases, comments and original line breaks.
    data = text.encode()
    lines = [0] + [m.end() for m in re.finditer(rb"\r\n?|\n", data)]
    patches = []
    for node, old, new in edits:
        start = lines[node.lineno-1] + node.col_offset
        if isinstance(node, ast.ImportFrom):
            match = re.compile(rb"from[ \t]+").match(data, start)
            _check(match, f"Import with ambiguous formatting in {path}.")
            start = match.end()
        _check(data.startswith(old.encode(), start), f"Non-canonical import in {path}.")
        patches.append((start, start + len(old.encode()), new.encode()))
    pos, result = 0, bytearray()
    for start, end, replacement in sorted(patches):
        result.extend(data[pos:start])
        result.extend(replacement)
        pos = end
    result.extend(data[pos:])
    output = result.decode()
    _check(ast.dump(ast.parse(output)) == ast.dump(tree), f"Unexpected AST change in {path}.")
    return output


def rewrite(project, moves: dict[str, str]) -> dict[str, str]:
    """Return only changed text, indexed by its path before the move."""
    if not moves:
        return {}
    plan = _layout(project, moves)
    changed = {}
    for path in sorted(plan.before):
        raw = project.files[path]
        text = raw.removeprefix("\ufeff")
        if path in moves:
            _check(not text.startswith("#!"), f"Executable script in {path}.")
        try:
            tree = ast.parse(text)
            compile(tree, "<baliza>", "exec", dont_inherit=True)
            output = _rewrite(project, path, tree, text, plan)
            if output != text:
                compile(output, "<baliza>", "exec", dont_inherit=True)
                changed[path] = ("\ufeff" if raw != text else "") + output
        except (SyntaxError, RecursionError, OverflowError) as exc:
            raise ValueError(f"Invalid or overly complex Python in {path}.") from exc
    return changed
