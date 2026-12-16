"""Resumo optativo no rodapé. Mantém as diretivas e as linhas de origem intactas."""
import ast
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import re
from tokenize import detect_encoding

from .languages import LANGUAGES, _NAME, _program, _tokens


_MARK = "baliza:doc"
_GENERATED = re.compile(r"@generated\b|code generated\b|do not edit\b|não edite\b", re.I)
_SCRIPT = {"TypeScript", "JavaScript"}


def _python(data):
    encoding, _ = detect_encoding(BytesIO(data).readline)
    if encoding not in {"utf-8", "utf-8-sig", "utf8"}:
        raise ValueError("a anotação exige um arquivo UTF-8")
    tree = ast.parse(data)
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [node.name for node in tree.body
            if isinstance(node, definitions) and not node.name.startswith("_")]


def _exports(words, i):
    default = words[i] == "default"
    if default:
        i += 1
    if words[i] in {"async", "abstract", "declare"} or words[i:i+2] == ["const", "enum"]:
        i += 1
    if not default and (words[i] == "{" or words[i:i+2] == ["type", "{"]):
        # export { local as externo, outro } ou export type { T }.
        i += 1 if words[i] == "{" else 2
        while words[i] and words[i] != "}":
            if _NAME.fullmatch(words[i]) and words[i+1] in {",", "}"}:
                yield words[i]
            i += 1
    elif words[i] in {"function", "class", "const", "let", "var", "type", "interface", "enum"}:
        i += 1
        if _NAME.fullmatch(words[i]) and words[i] not in {"extends", "implements"}:
            yield words[i] + (" (padrão)" if default else "")
    elif default and _NAME.fullmatch(words[i]) and words[i+1] in {";", ""}:
        yield words[i] + " (padrão)"


def _declarations(source, language):
    """Só nomes no nível do módulo. A leitura lexical não certifica a sintaxe."""
    # A sentinela precisa estar fora de literais e comentários, inclusive no EOF.
    tokens = list(_tokens(source + "\nbaliza_eof", language, 1))
    if not tokens or tokens.pop() != ("baliza_eof", source.count("\n") + 2):
        raise ValueError("fim de arquivo ambíguo para inserir o comentário")
    words = [word for word, _ in tokens] + [""] * 5
    stack, pairs = [], {"{": "}", "(": ")", "[": "]"}
    for i, (word, _) in enumerate(tokens):
        if word in pairs:
            stack.append(pairs[word])
        elif word in pairs.values():
            if not stack or stack.pop() != word:
                raise ValueError("delimitadores inconsistentes")
        elif not stack:
            if language in _SCRIPT:
                if word == "export" and (not i or words[i-1] not in {".", "?."}):
                    yield from _exports(words, i+1)
                elif (word == "exports" and words[i+1] == "." and words[i+3] == "="
                      and words[i+4] not in {"=", ">"}
                      and (not i or words[i-1] in {";", "}"} or words[i-2:i] == ["module", "."])):
                    yield words[i+2]
            elif language == "Go" and word in {"func", "type"} and words[i+1][:1].isupper():
                yield words[i+1]
            elif language == "Rust" and word == "pub":
                j = i + (2 if words[i+1] == "async" else 1)
                if words[j] in {"fn", "struct", "enum", "trait", "type"}:
                    yield words[j+1]
    if stack:
        raise ValueError("delimitadores incompletos")


def _summary(verb, names):
    names = list(dict.fromkeys(n for n in names if _NAME.fullmatch(n.removesuffix(" (padrão)"))))
    for count in range(min(8, len(names)), 0, -1):
        parts = names[:count]
        if len(names) > count:
            parts.append(f"mais {len(names) - count}")
        listed = ", ".join(parts[:-1]) + " e " + parts[-1] if len(parts) > 1 else parts[0]
        if len(listed) <= 70:
            return f"{verb} {listed}."
    raise ValueError("sem declarações adequadas para um resumo curto")


def _line(prefix, summary):
    checksum = sha256(summary.encode("utf-8")).hexdigest()[:12]
    return f"{prefix} {_MARK}[{checksum}] {summary}"


def _python_role(source, names):
    # Não reproduza literais da aplicação. Só documente a primeira instrução do ramo.
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    local = {node.name for node in functions} - names
    delegated = None
    for fn in functions:
        if fn.name not in names:
            continue
        for stmt in fn.body:
            if isinstance(stmt, ast.Return) and not delegated:
                call = stmt.value.value if isinstance(stmt.value, ast.Await) else stmt.value
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in local:
                    note = f"{fn.name} chama {call.func.id}."
                    if len(note) <= 86:
                        delegated = note
            if not isinstance(stmt, ast.If):
                continue
            result = stmt.body[0]
            if isinstance(result, ast.Raise):
                verb = "lança exceção"
            elif (isinstance(result, ast.Return) and isinstance(result.value, ast.Constant)
                  and result.value.value is False):
                verb = "retorna False"
            else:
                continue
            if not all(isinstance(n, (ast.Name, ast.Attribute, ast.Load, ast.Compare, ast.cmpop,
                                      ast.UnaryOp, ast.Not))
                       or isinstance(n, ast.Constant) and n.value in (None, True, False)
                       for n in ast.walk(stmt.test)):
                continue
            note = f"{fn.name} {verb} se {ast.unparse(stmt.test)}."
            if len(note) <= 86:
                return note
    return delegated


def _refusal(words, branch):
    """Aceite ok literal, sem sobrescrita por outra chave ou operador de expansão."""
    if (words[branch:branch+5] != ["return", "{", "ok", ":", "false"]
            or words[branch+5] not in {",", "}"}):
        return False
    for i in range(branch + 5, min(len(words), branch + 32)):
        if words[i] == "}":
            return words[i+1] in {";", "}"}
        if (words[i] in ("{", "ok", "[") or words[i:i+3] == [".", ".", "."]
                or words[i:i+2] == ["''", ":"]):
            return False
    return False


def _role(source, language, names):
    """Ramo de recusa, operação observada ou delegação entre funções da mesma fonte."""
    if len(source) > 256 * 1024 or not names:
        return
    exports = {n.removesuffix(" (padrão)") for n in names}
    if language == "Python":
        return _python_role(source, exports)
    tokens = list(_tokens(source, language, 1))
    symbols, calls = _program(tokens, language)
    functions = [s for s in symbols if s["kind"] == "function"]
    if not functions or len(functions) > 128:
        return
    words = [w for w, _ in tokens] + [""] * 12
    choices = []

    def offer(rank, line, fact):
        # Não atribua uma operação de função interna à função que a contém.
        matches = [s["name"] for s in functions if s["line"] <= line <= s["end"]]
        if len(matches) == 1 and matches[0] in exports:
            note = f"{matches[0]} {fact}."
            if len(note) <= 86:
                choices.append((rank, line, note))

    if language in _SCRIPT:
        depth = 0
        for i, (word, line) in enumerate(tokens):
            depth += (word == "{") - (word == "}")
            if depth == 1 and word == "if" and words[i+1] == "(":
                j = i + 2
                while j < i+10 and words[j] not in {"", ")"}:
                    j += 1
                condition = "".join(words[i+2:j])
                if (words[j] != ")" or any(_NAME.fullmatch(words[k]) and _NAME.fullmatch(words[k+1])
                                            for k in range(i+2, j-1))
                        or not re.fullmatch(r"!?[\w$]+(?:\.[\w$]+)?(?:[<>]=?0|[!=]={1,2}(?:null|false|0))?",
                                            condition)):
                    continue
                branch = j + 1 + int(words[j+1] == "{")
                if _refusal(words, branch) and tokens[branch][1] == tokens[branch+1][1]:
                    offer(0, line, f"retorna ok=false se {condition}")
                elif words[branch] == "throw":
                    offer(3, line, f"lança erro se {condition}")
            if words[i+1] == "." and words[i+3] == "(" and words[i-1] not in {".", "?."}:
                operation = word + "." + words[i+2]
                if operation == "prisma.$transaction":
                    offer(1, line, "agrupa operações em prisma.$transaction")
                elif operation in {"Intl.NumberFormat", "Intl.DateTimeFormat", "Math.round"}:
                    offer(2, line, "usa " + operation)
    if not choices:
        local = {s["name"] for s in functions}
        bare = {(word, line) for i, (word, line) in enumerate(tokens)
                if words[i+1] == "(" and words[i-1] not in {".", "?.", "::"}}
        for name, line in calls:
            if name in local and name not in exports and (name, line) in bare:
                offer(4, line, f"chama {name}")
    if choices:
        return min(choices)[2]


def annotate(path: str, data: bytes, *, responsibility=False) -> bytes:
    """Insere ou atualiza uma linha gerenciada sem reformatar o arquivo."""
    language = LANGUAGES.get(PurePosixPath(path).suffix.lower())
    if language not in _SCRIPT | {"Python", "Go", "Rust"}:
        raise ValueError(f"anotação indisponível para {path}")
    text = data.decode("utf-8-sig")
    if ("\x00" in text or re.search(r"\r(?!\n)", text) or _GENERATED.search(text[:1024])
            or path.lower().endswith((".d.ts", ".d.mts", ".d.cts", ".min.js"))
            or "sourceMappingURL=" in text):
        raise ValueError(f"arquivo binário, gerado ou incompatível para anotação em {path}")
    prefix = "#" if language == "Python" else "//"
    newline = "\r\n" if "\r\n" in text else "\n"
    ending = newline if text.endswith("\n") else ""
    source = text
    if _MARK in text:
        before, sep, footer = text.removesuffix(ending).rpartition("\n")
        if not sep or text.count(_MARK) != 1 or footer != _line(prefix, footer.partition("] ")[2]):
            raise ValueError(f"anotação editada, movida ou duplicada em {path}")
        source = before + sep
    elif not ending:
        source += newline
    try:
        names = list(_python(data) if language == "Python" else _declarations(source, language))
        summary = _role(source, language, names) if responsibility else None
        if not summary:
            summary = _summary("O módulo define" if language == "Python" else "Exporta", names)
        codec = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
        updated = (source + _line(prefix, summary) + ending).encode(codec)
        if language == "Python" and ast.dump(ast.parse(data)) != ast.dump(ast.parse(updated)):
            raise ValueError(f"anotação alteraria a estrutura Python em {path}")
        return updated
    except (SyntaxError, RecursionError) as exc:
        raise ValueError(f"código inválido para anotação em {path}") from exc
