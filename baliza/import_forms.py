"""Resolve a bounded set of Python import forms without executing source."""
import ast
from dataclasses import dataclass
import re

DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\Z", re.ASCII)
NAMED = {"importlib.import_module", "builtins.__import__"}
FILE_LOADERS = {
    "importlib.util.spec_from_file_location": (1, "location"),
    "importlib.machinery.SourceFileLoader": (1, "path"),
    "importlib.machinery.SourcelessFileLoader": (1, "path"),
    "runpy.run_path": (0, "path_name"),
}

@dataclass(frozen=True)
class DynamicReference:
    module: str | None
    line: int
    attribute: str | None = None
    file: ast.expr | None = None
    kind: str = "name"

def package_target(current: str, dots: int, module: str = "") -> str | None:
    parts = current.split(".") if current else []
    if dots < 1 or dots > len(parts):
        return None
    return ".".join(parts[:len(parts) - dots + 1] + ([module] if module else []))

def name_of(value: ast.AST) -> str | None:
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute) and (base := name_of(value.value)):
        return f"{base}.{value.attr}"
    return None

def literal(value: ast.expr | None) -> str | None:
    return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else None

def arg(call: ast.Call, idx: int, key: str) -> ast.expr | None:
    return call.args[idx] if len(call.args) > idx else next(
        (entry.value for entry in call.keywords if entry.arg == key), None
    )

def named_target(call: ast.Call, func: str, package: str) -> str | None:
    name = literal(arg(call, 0, "name"))
    if name is None:
        return None
    if func == "importlib.import_module":
        if name.startswith("."):
            rest = name.lstrip(".")
            package_arg = arg(call, 1, "package")
            anchor = literal(package_arg)
            if isinstance(package_arg, ast.Name) and package_arg.id == "__package__":
                anchor = package
            if anchor and DOTTED.fullmatch(anchor) and (not rest or DOTTED.fullmatch(rest)):
                return package_target(anchor, len(name)-len(rest), rest)
            return None
    else:
        level_arg = arg(call, 4, "level")
        if level_arg is not None and not (isinstance(level_arg, ast.Constant) and level_arg.value == 0):
            return None
        fromlist = arg(call, 3, "fromlist")
        if fromlist is not None and not (
            (isinstance(fromlist, (ast.List, ast.Tuple)) and not fromlist.elts)
            or (isinstance(fromlist, ast.Constant) and fromlist.value is None)
        ):
            return None
    return name if DOTTED.fullmatch(name) else None

def dynamics(tree: ast.Module, package: str):
    aliases = {"__import__": "builtins.__import__"}
    relevant = {"importlib", "builtins", "runpy", "pathlib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for binding in node.names:
                head = binding.name.split(".")[0]
                if head in relevant:
                    aliases[binding.asname or head] = binding.name if binding.asname else head
        elif isinstance(node, ast.ImportFrom) and not node.level and (node.module or "").split(".")[0] in relevant:
            for binding in node.names:
                aliases[binding.asname or binding.name] = f"{node.module}.{binding.name}"
    def qualified(expr):
        raw=name_of(expr)
        if not raw:
            return None
        head, *tail=raw.split(".")
        return ".".join([aliases.get(head, head), *tail])
    refs={}
    attrs={}
    writes={}
    bindings={}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Call):
            attrs.setdefault(node.value, set()).add(node.attr)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            writes[node.id]=writes.get(node.id, 0)+1
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(target, ast.Name):
                    bindings[target.id]=node.value
        if not isinstance(node, ast.Call):
            continue
        function=qualified(node.func)
        if function in NAMED:
            refs[node]=named_target(node,function,package)
        elif function in FILE_LOADERS:
            yield DynamicReference(None,node.lineno,file=arg(node,*FILE_LOADERS[function]),kind="file")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            key=node.value.id
            if key in bindings and writes.get(key)==1:
                attrs.setdefault(bindings[key], set()).add(node.attr)
        if isinstance(node, ast.Call) and qualified(node.func) in {"getattr","builtins.getattr"}:
            val=arg(node,0,"object")
            target=val if isinstance(val,ast.Call) else bindings.get(val.id) if isinstance(val,ast.Name) else None
            if target in refs:
                attrs.setdefault(target,set()).add(literal(arg(node,1,"name")) or "*")
    for call, mod in refs.items():
        accessed=attrs.get(call)
        if accessed:
            for symbol in sorted(accessed):
                yield DynamicReference(mod,call.lineno,attribute=symbol)
        else:
            yield DynamicReference(mod,call.lineno)

def source_relative_path(value: ast.expr | None, source: str) -> str | None:
    """Recognize literals and Path(__file__).parent / 'relative.py'."""
    from pathlib import PurePosixPath
    def parts(node):
        if (text := literal(node)) is not None:
            return False, text
        if isinstance(node,ast.Attribute) and node.attr=="parent" and isinstance(node.value,ast.Call):
            inner=node.value
            raw=name_of(inner.func)
            if raw in {"Path","pathlib.Path"} and len(inner.args)==1 and not inner.keywords:
                x=inner.args[0]
                if isinstance(x,ast.Name) and x.id=="__file__":
                    return True, PurePosixPath(source).parent.as_posix()
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Div):
            parent=parts(node.left)
            right=literal(node.right)
            if parent and right and not PurePosixPath(right).is_absolute():
                return parent[0], parent[1]+"/"+right
        return None
    result=parts(value)
    return result[1] if result else None

def entry_reexports(tree: ast.Module, public: frozenset[str]):
    """Flag direct public aliases from deliberately private source symbols."""
    tainted = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for symbol in stmt.names:
                local = symbol.asname or symbol.name.split(".")[0]
                private = any(part.startswith("_") for part in symbol.name.split("."))
                if private and symbol.name != "*":
                    tainted[local]=symbol.name
                else:
                    tainted.pop(local,None)
                if local in public and private:
                    yield stmt.lineno,local,symbol.name
        elif isinstance(stmt, (ast.Assign,ast.AnnAssign)):
            value=stmt.value
            origin=name_of(value) if value is not None else None
            leaves=origin.split(".") if origin else []
            private = bool(leaves and (leaves[0] in tainted or any(p.startswith("_") for p in leaves)))
            for target in stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]:
                if not isinstance(target,ast.Name):
                    continue
                if private:
                    tainted[target.id]=origin
                    if target.id in public:
                        yield stmt.lineno,target.id,origin
                else:
                    tainted.pop(target.id,None)
