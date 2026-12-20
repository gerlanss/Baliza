"""Conservative extraction of independent functions. Does not read or execute the project."""
import ast
from bisect import bisect_left
import codecs
from heapq import nlargest
from io import BytesIO
from itertools import chain
import keyword
from pathlib import PurePosixPath
import re
import symtable
import sys
from tokenize import detect_encoding
from unicodedata import normalize

from .code_docs import _GENERATED
from .frameworks import _Source
from .portable import _TEST
from .rules import GENERIC, LIMIT, WARNING


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _python(text, name, target):
    top = target.parent == PurePosixPath(".")
    _require(target.stem.isidentifier() and normalize("NFKC", target.stem) == target.stem
             and not keyword.iskeyword(target.stem)
             and not target.stem.startswith("__")
             and not (top and target.stem in sys.stdlib_module_names),
             "Invalid or reserved Python module name.")
    tree = ast.parse(text)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    _require(len(functions) == 1, "Specify exactly one module-level Python function.")
    fn = functions[0]
    args = fn.args
    _require(not (fn.decorator_list or getattr(fn, "type_params", ()) or args.defaults
                  or args.kwonlyargs or args.vararg or args.kwarg),
             "Extraction requires a simple function without decorators or default values.")
    for node in ast.walk(tree):
        if node is fn:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _require(node.name != name, "Another declaration has this name.")
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            _require(node.id != name, "The symbol is also reassigned.")
        elif isinstance(node, ast.alias):
            alias = node.asname or node.name.split(".")[0]
            _require(alias not in {"*", name}, "Ambiguous import in the module.")
    table = symtable.symtable(text, "<origem>", "exec")
    bound = {s.get_name() for s in table.get_symbols() if s.is_local() or s.is_assigned()}
    params = args.posonlyargs + args.args
    for hint in [fn.returns, *(arg.annotation for arg in params)]:
        if hint is not None:
            _require(isinstance(hint, ast.Name) and hint.id in {"bool", "int", "float", "str"}
                     and hint.id not in bound, "Python type annotation depends on the module.")
    names = {arg.arg for arg in params}
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    _require(body and isinstance(body[-1], ast.Return), "Expected a simple return.")
    for item in body:
        if item is not body[-1]:
            _require(isinstance(item, ast.Assign) and len(item.targets) == 1
                     and isinstance(item.targets[0], ast.Name),
                     "Only simple local assignments before the return are supported.")
        _require(item.value is not None, "Return without an expression.")
        for node in ast.walk(item.value):
            if isinstance(node, ast.Name):
                _require(node.id in names, f"External dependency in the function: {node.id}.")
            else:
                _require(isinstance(node, (ast.Load, ast.Constant, ast.BinOp, ast.operator,
                                           ast.UnaryOp, ast.unaryop, ast.BoolOp, ast.boolop,
                                           ast.Compare, ast.cmpop, ast.IfExp)),
                         "The Python expression is not independent enough to move.")
        if isinstance(item, ast.Assign):
            names.add(item.targets[0].id)

    lines = text.split("\n")
    first, last = fn.lineno - 1, fn.end_lineno
    _require(lines[first].startswith("def "), "The function must start on its own line.")
    prefix = ""
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
            _require(all(alias.name == "annotations" for alias in stmt.names),
                     "Unsupported __future__ directive.")
            prefix = "from __future__ import annotations\n\n"
    moved = prefix + "\n".join(lines[first:last]) + "\n"
    module = ("" if top else ".") + target.stem
    lines[first:last] = [f"from {module} import {name} as {name}"]
    result = "\n".join(lines)
    for code in (result, moved):
        compile(code, "<extraction>", "exec", dont_inherit=True)
    return result, moved


_MATH = {"abs", "ceil", "floor", "round", "trunc", "min", "max", "pow", "sqrt", "sign"}


def _arithmetic(node, params, used):
    """Only the arithmetic subset common to JS and Python expression grammar."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return
    if isinstance(node, ast.Name) and node.id in params:
        return
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _arithmetic(node.operand, params, used)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult,
                                                           ast.Div, ast.Pow, ast.Mod)):
        _arithmetic(node.left, params, used)
        return _arithmetic(node.right, params, used)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if node.value.id == "Number" and node.attr == "EPSILON":
            used.add("Number")
            return
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        owner = node.func.value
        if (isinstance(owner, ast.Name) and owner.id == "Math"
                and node.func.attr in _MATH and not node.keywords):
            used.add("Math")
            for arg in node.args:
                _arithmetic(arg, params, used)
            return
    raise ValueError("The expression uses an unsupported call or dependency.")


def _script(text, name, target):
    _require(re.fullmatch(r"[A-Za-z_][\w-]*", target.stem, re.ASCII),
             "Ambiguous destination filename.")
    source = _Source(text)
    _require(not source.text.lstrip().startswith(("'", '"', "#!"))
             and not re.search(r"[\x60\u2028\u2029\ufeff]|@ts-|@flow|eslint-disable-next-line|\\\n", text)
             and not re.search(r"""['"\\@]""", source.code),
             "A module directive or syntax prevents safe extraction.")
    declarations = list(re.finditer(rf"^export[ \t]+function[ \t]+{name}\b", source.code, re.M))
    _require(len(declarations) == 1, "Specify one export function declaration on its own line.")
    match = declarations[0]
    start = match.start()
    end = text.find("}", match.end()) + 1
    trailing = text[end:].split("\n", 1)[0]
    _require(end and trailing.strip() in {"", ";"},
             "The function must end on its own line.")
    before, after = source.code[:start], source.code[end:]
    rest = before + "\n" + after
    _require("/" not in rest, "Ambiguous slash outside the function in the module.")
    for block in (before, after):
        stack = []
        for token in re.findall(r"[(){}\[\]]", block):
            if token in "([{":
                stack.append(token)
            else:
                _require(stack and stack.pop() == {")": "(", "]": "[", "}": "{"}[token],
                         "Ambiguous delimiters in the module.")
        _require(not stack, "The function must be at module level.")
    _require(not re.search(rf"(?<![\w$]){name}(?![\w$]|\s*\()|\bfunction\s*(?:\*\s*)?{name}\b", rest),
             "Another definition or use of the symbol exists beyond direct calls.")
    part = text[match.end():end]
    hint = r"(?:\s*:\s*(?:number|string|boolean))?" if target.suffix == ".ts" else ""
    signature = re.match(rf"\s*\(([^()]*)\){hint}\s*{{\s*return[ \t]+(?=\S)", part)
    _require(signature, "Expected a simple function with a single arithmetic return.")
    params = set()
    args = signature[1].strip()
    for param in args.removesuffix(",").split(",") if args else []:
        param = re.fullmatch(rf"([A-Za-z_]\w*){hint}", param.strip(), re.ASCII)
        _require(param and param[1] not in params and param[1] not in {"Math", "Number", "this", "arguments"},
                 "Unsupported parameter, type, or default value.")
        params.add(param[1])
    expr = part[signature.end():-1].strip().removesuffix(";").strip()
    _require(re.fullmatch(r"[\w\s(),.+*/%-]+", expr, re.ASCII)
             and not re.search(r"\+\+|--|//|/\*|\*/", expr),
             "Expected an arithmetic expression without side effects.")
    used = set()
    _arithmetic(ast.parse(f"({expr})", mode="eval").body, params, used)
    for builtin in used:
        declarations = rf"\b(?:function|namespace)\s*(?:\*\s*)?{builtin}\b"
        _require(not re.search(rf"\b{builtin}\b(?!\s*[.(])|{declarations}", rest),
                 f"Could not confirm that {builtin} is global.")

    module = target.name
    if target.suffix == ".ts":
        js = re.search(r"""\bfrom\s*["']\.\.?/[^"'\n]*\.js["']""", source.text)
        module = target.stem + (".js" if js else "")
    first = len(source.text) - len(source.text.lstrip())
    line = text.rfind("\n", 0, first) + 1
    _require(not text[line:first].strip(), "Comment adjacent to the first statement.")
    imported = f'import {{ {name} }} from "./{module}";\n'
    result = (text[:line] + imported + text[line:start]
              + f"export {{ {name} }};" + text[end+len(trailing):])
    return result, text[start:end] + "\n"


def extract(path: str, data: bytes, symbol: str, destination: str) -> tuple[bytes, bytes]:
    """Plan replacement by a re-export and return (source, new module)."""
    origin, target = PurePosixPath(path), PurePosixPath(destination)
    _require(origin.parent == target.parent and origin.suffix == target.suffix
             and origin.stem.casefold() != target.stem.casefold(),
             "Choose another file in the same folder with the same extension.")
    _require(symbol.isidentifier() and (origin.suffix == ".py" or symbol.isascii()), "Invalid function name.")
    codec = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
    text = data.decode(codec)
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace(newline, "\n")
    _require("\r" not in text and (newline == "\n" or b"\n" not in data.replace(b"\r\n", b"")),
             "Mixed or incompatible line endings.")
    try:
        if origin.suffix == ".py":
            _require(detect_encoding(BytesIO(data).readline)[0] == codec,
                     "Extraction requires a UTF-8 file.")
            result, moved = _python(text, symbol, target)
        elif origin.suffix in (".js", ".mjs", ".ts") and not origin.name.endswith(".d.ts"):
            result, moved = _script(text, symbol, target)
        else:
            raise ValueError("Extraction supports only .py, .ts, .js, and .mjs modules.")
    except (SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid or overly complex syntax for extraction.") from exc
    return result.replace("\n", newline).encode(codec), moved.replace("\n", newline).encode(codec)


_SKIP = re.compile(
    r"(?:^|[/_.-])(?:migrations?|migrate|tests?|specs?|fixtures?|mocks?|e2e|vendor|generated|gen|pb2|min)"
    r"(?:[/_.-]|$)|(?:^|/)(?:con|prn|aux|nul|com\d|lpt\d)(?:[./]|$)", re.I)


def _occupied(paths, module):
    # A name can collide with another extension, a .d.ts declaration or a folder.
    exact = bisect_left(paths, module)
    if exact < len(paths) and paths[exact] == module:
        return True
    for prefix in (module + ".", module + "/"):
        index = bisect_left(paths, prefix)
        if index < len(paths) and paths[index].startswith(prefix):
            return True
    return False


def _shortlist(record, text, python):
    """Use the index to avoid simulating methods, closures and external calls."""
    calls = [c["line"] for c in record["calls"] if python or c["name"] not in _MATH]
    lines = text.split("\n")
    prefix = "def " if python else "export"
    for symbol in record["symbols"]:
        name, start, end = symbol["name"], symbol["line"], symbol["end"]
        if (symbol["kind"] != "function" or len(name) > 80 or not name.isidentifier()
                or name.startswith("__") or not (1 if python else 2) <= end - start < LIMIT
                or not 1 <= start <= len(lines) or not lines[start-1].startswith(prefix)):
            continue
        index = bisect_left(calls, start)
        if index == len(calls) or calls[index] > end:
            yield symbol


def candidates(project, pressure, *, focused=None) -> list[list[str]]:
    """Up to five simulated extractions. Uses only the snapshot, without further disk reads."""
    focused = focused or {}
    if not pressure and not focused:
        return []
    long_files = {r["path"] for r in pressure}
    pressure = [*pressure, *(dict(path=p,lines=len(project.files[p].splitlines()))
                            for p in sorted(focused) if p not in long_files)]
    known = sorted(p.casefold() for p in chain(project.files, project.skipped))
    plans, sources, targets = [], set(), set()
    # Limit total reanalysis to 2 MiB and 32 attempts, up to four per source.
    budget = 2 * 1024 * 1024
    for row in pressure:
        if len(plans) == 5 or budget <= 0:
            break
        path = row["path"]
        small = row["lines"] < WARNING
        if ((small and path not in focused) or path in sources or _TEST.search(path) or _SKIP.search(path)
                or not path.endswith((".py", ".ts", ".js", ".mjs")) or path.endswith(".d.ts")):
            continue
        file = PurePosixPath(path)
        python = file.suffix == ".py"
        if any(part.startswith(".") for part in file.parts) or (
                python and file.parent.parts and str(file.parent/"__init__.py") not in project.records):
            continue
        text = project.files[path]
        if len(text) > budget or _GENERATED.search(text[:1024]) or re.search(
                r"auto[- ]?generated|generated (?:file|by)", text[:1024], re.I):
            continue
        viable = _shortlist(project.records[path], text, python)
        if small:
            viable = (s for s in viable if s["name"] in focused[path] and s["end"]-s["line"] >= 3)
        ranked = nlargest(4, viable, key=lambda s: s["end"] - s["line"])
        if not ranked:
            continue
        data = text.encode("utf-8")
        original = len(data.splitlines())
        if original < WARNING and not small:
            continue
        for symbol in ranked:
            name = symbol["name"]
            stem = re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", name)
            stem = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", stem).lower()
            if not python:
                stem = stem.replace("_", "-")
            target = str(file.with_name(stem + file.suffix))
            module = str(file.parent/stem).casefold()
            if GENERIC.search(stem) or _SKIP.search(target) or module in targets or _occupied(known, module):
                continue
            if len(data) > budget:
                break
            budget -= max(65536, len(data))
            try:
                result, moved = extract(path, data, name, target)
            except ValueError:
                continue
            if len(result.splitlines()) < original and len(moved.splitlines()) <= LIMIT:
                plans.append([path, name, target])
                sources.add(path)
                targets.add(module)
                break
    return plans
