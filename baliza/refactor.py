"""Extração conservadora de funções independentes. Não lê nem executa o projeto."""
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
             "Nome de módulo Python inválido ou reservado.")
    tree = ast.parse(text)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    _require(len(functions) == 1, "Indique uma função Python única no nível do módulo.")
    fn = functions[0]
    args = fn.args
    _require(not (fn.decorator_list or getattr(fn, "type_params", ()) or args.defaults
                  or args.kwonlyargs or args.vararg or args.kwarg),
             "A extração requer uma função simples sem decoradores ou valores padrão.")
    for node in ast.walk(tree):
        if node is fn:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _require(node.name != name, "Há outra declaração com esse nome.")
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            _require(node.id != name, "O símbolo também é reatribuído.")
        elif isinstance(node, ast.alias):
            alias = node.asname or node.name.split(".")[0]
            _require(alias not in {"*", name}, "Importação ambígua no módulo.")
    table = symtable.symtable(text, "<origem>", "exec")
    bound = {s.get_name() for s in table.get_symbols() if s.is_local() or s.is_assigned()}
    params = args.posonlyargs + args.args
    for hint in [fn.returns, *(arg.annotation for arg in params)]:
        if hint is not None:
            _require(isinstance(hint, ast.Name) and hint.id in {"bool", "int", "float", "str"}
                     and hint.id not in bound, "Anotação de tipo Python depende do módulo.")
    names = {arg.arg for arg in params}
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    _require(body and isinstance(body[-1], ast.Return), "Esperado um retorno simples.")
    for item in body:
        if item is not body[-1]:
            _require(isinstance(item, ast.Assign) and len(item.targets) == 1
                     and isinstance(item.targets[0], ast.Name),
                     "Apenas atribuições locais simples antes do retorno são suportadas.")
        _require(item.value is not None, "Retorno sem expressão.")
        for node in ast.walk(item.value):
            if isinstance(node, ast.Name):
                _require(node.id in names, f"Dependência externa na função: {node.id}.")
            else:
                _require(isinstance(node, (ast.Load, ast.Constant, ast.BinOp, ast.operator,
                                           ast.UnaryOp, ast.unaryop, ast.BoolOp, ast.boolop,
                                           ast.Compare, ast.cmpop, ast.IfExp)),
                         "A expressão Python não é independente o suficiente para mover.")
        if isinstance(item, ast.Assign):
            names.add(item.targets[0].id)

    lines = text.split("\n")
    first, last = fn.lineno - 1, fn.end_lineno
    _require(lines[first].startswith("def "), "A função deve começar em uma linha própria.")
    prefix = ""
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
            _require(all(alias.name == "annotations" for alias in stmt.names),
                     "Diretiva __future__ sem suporte.")
            prefix = "from __future__ import annotations\n\n"
    moved = prefix + "\n".join(lines[first:last]) + "\n"
    module = ("" if top else ".") + target.stem
    lines[first:last] = [f"from {module} import {name} as {name}"]
    result = "\n".join(lines)
    for code in (result, moved):
        compile(code, "<extração>", "exec", dont_inherit=True)
    return result, moved


_MATH = {"abs", "ceil", "floor", "round", "trunc", "min", "max", "pow", "sqrt", "sign"}


def _arithmetic(node, params, used):
    """Só o subconjunto aritmético comum ao JS e à gramática de expressões Python."""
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
    raise ValueError("A expressão usa uma chamada ou dependência sem suporte.")


def _script(text, name, target):
    _require(re.fullmatch(r"[A-Za-z_][\w-]*", target.stem, re.ASCII),
             "Nome de arquivo de destino ambíguo.")
    source = _Source(text)
    _require(not source.text.lstrip().startswith(("'", '"', "#!"))
             and not re.search(r"[\x60\u2028\u2029\ufeff]|@ts-|@flow|eslint-disable-next-line|\\\n", text)
             and not re.search(r"""['"\\@]""", source.code),
             "Diretiva ou sintaxe do módulo impede a extração segura.")
    declarations = list(re.finditer(rf"^export[ \t]+function[ \t]+{name}\b", source.code, re.M))
    _require(len(declarations) == 1, "Indique uma única declaração export function em linha própria.")
    match = declarations[0]
    start = match.start()
    end = text.find("}", match.end()) + 1
    trailing = text[end:].split("\n", 1)[0]
    _require(end and trailing.strip() in {"", ";"},
             "A função deve terminar em uma linha própria.")
    before, after = source.code[:start], source.code[end:]
    rest = before + "\n" + after
    _require("/" not in rest, "Barra ambígua fora da função no módulo.")
    for block in (before, after):
        stack = []
        for token in re.findall(r"[(){}\[\]]", block):
            if token in "([{":
                stack.append(token)
            else:
                _require(stack and stack.pop() == {")": "(", "]": "[", "}": "{"}[token],
                         "Delimitadores ambíguos no módulo.")
        _require(not stack, "A função precisa estar no nível do módulo.")
    _require(not re.search(rf"(?<![\w$]){name}(?![\w$]|\s*\()|\bfunction\s*(?:\*\s*)?{name}\b", rest),
             "Há outra definição ou uso do símbolo além de chamadas diretas.")
    part = text[match.end():end]
    hint = r"(?:\s*:\s*(?:number|string|boolean))?" if target.suffix == ".ts" else ""
    signature = re.match(rf"\s*\(([^()]*)\){hint}\s*{{\s*return[ \t]+(?=\S)", part)
    _require(signature, "Esperada uma função simples com um único retorno aritmético.")
    params = set()
    args = signature[1].strip()
    for param in args.removesuffix(",").split(",") if args else []:
        param = re.fullmatch(rf"([A-Za-z_]\w*){hint}", param.strip(), re.ASCII)
        _require(param and param[1] not in params and param[1] not in {"Math", "Number", "this", "arguments"},
                 "Parâmetro, tipo ou valor padrão sem suporte.")
        params.add(param[1])
    expr = part[signature.end():-1].strip().removesuffix(";").strip()
    _require(re.fullmatch(r"[\w\s(),.+*/%-]+", expr, re.ASCII)
             and not re.search(r"\+\+|--|//|/\*|\*/", expr),
             "Esperada uma expressão aritmética sem efeitos colaterais.")
    used = set()
    _arithmetic(ast.parse(f"({expr})", mode="eval").body, params, used)
    for builtin in used:
        declarations = rf"\b(?:function|namespace)\s*(?:\*\s*)?{builtin}\b"
        _require(not re.search(rf"\b{builtin}\b(?!\s*[.(])|{declarations}", rest),
                 f"Não foi possível confirmar que {builtin} é global.")

    module = target.name
    if target.suffix == ".ts":
        js = re.search(r"""\bfrom\s*["']\.\.?/[^"'\n]*\.js["']""", source.text)
        module = target.stem + (".js" if js else "")
    first = len(source.text) - len(source.text.lstrip())
    line = text.rfind("\n", 0, first) + 1
    _require(not text[line:first].strip(), "Comentário junto à primeira instrução.")
    imported = f'import {{ {name} }} from "./{module}";\n'
    result = (text[:line] + imported + text[line:start]
              + f"export {{ {name} }};" + text[end+len(trailing):])
    return result, text[start:end] + "\n"


def extract(path: str, data: bytes, symbol: str, destination: str) -> tuple[bytes, bytes]:
    """Planeja a troca por uma reexportação e devolve (origem, módulo novo)."""
    origin, target = PurePosixPath(path), PurePosixPath(destination)
    _require(origin.parent == target.parent and origin.suffix == target.suffix
             and origin.stem.casefold() != target.stem.casefold(),
             "Escolha outro arquivo na mesma pasta e com a mesma extensão.")
    _require(symbol.isidentifier() and (origin.suffix == ".py" or symbol.isascii()), "Nome de função inválido.")
    codec = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
    text = data.decode(codec)
    newline = "\r\n" if "\r\n" in text else "\n"
    text = text.replace(newline, "\n")
    _require("\r" not in text and (newline == "\n" or b"\n" not in data.replace(b"\r\n", b"")),
             "Finais de linha mistos ou incompatíveis.")
    try:
        if origin.suffix == ".py":
            _require(detect_encoding(BytesIO(data).readline)[0] == codec,
                     "A extração exige um arquivo UTF-8.")
            result, moved = _python(text, symbol, target)
        elif origin.suffix in (".js", ".mjs", ".ts") and not origin.name.endswith(".d.ts"):
            result, moved = _script(text, symbol, target)
        else:
            raise ValueError("A extração só aceita módulos .py, .ts, .js e .mjs.")
    except (SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("Sintaxe inválida ou complexa demais para extrair.") from exc
    return result.replace("\n", newline).encode(codec), moved.replace("\n", newline).encode(codec)


_SKIP = re.compile(
    r"(?:^|[/_.-])(?:migrations?|migrate|tests?|specs?|fixtures?|mocks?|e2e|vendor|generated|gen|pb2|min)"
    r"(?:[/_.-]|$)|(?:^|/)(?:con|prn|aux|nul|com\d|lpt\d)(?:[./]|$)", re.I)


def _occupied(paths, module):
    # Um nome pode colidir com outra extensão, uma declaração .d.ts ou uma pasta.
    exact = bisect_left(paths, module)
    if exact < len(paths) and paths[exact] == module:
        return True
    for prefix in (module + ".", module + "/"):
        index = bisect_left(paths, prefix)
        if index < len(paths) and paths[index].startswith(prefix):
            return True
    return False


def _shortlist(record, text, python):
    """Use o índice para poupar simulações com métodos, closures e chamadas externas."""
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
    """Até cinco extrações simuladas. Só usa o snapshot, sem novas leituras do disco."""
    focused = focused or {}
    if not pressure and not focused:
        return []
    long_files = {r["path"] for r in pressure}
    pressure = [*pressure, *(dict(path=p,lines=len(project.files[p].splitlines()))
                            for p in sorted(focused) if p not in long_files)]
    known = sorted(p.casefold() for p in chain(project.files, project.skipped))
    plans, sources, targets = [], set(), set()
    # Limita o total reanalisado a 2 MiB e 32 tentativas, até quatro por origem.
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
