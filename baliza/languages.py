"""Localização estática, sem executar o projeto. Fora de Python os vínculos são lexicais."""
import ast
from html.parser import HTMLParser
from pathlib import PurePath
import re


LANGUAGES = {
    **dict.fromkeys((".ts", ".tsx", ".mts", ".cts"), "TypeScript"),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), "JavaScript"),
    ".py": "Python", ".dart": "Dart", ".cs": "C#", ".java": "Java",
    ".go": "Go", ".rs": "Rust", ".lua": "Lua", ".php": "PHP",
    **dict.fromkeys((".cpp", ".cc", ".cxx", ".hpp", ".h"), "C++"),
    **dict.fromkeys((".sql", ".psql", ".ddl"), "SQL"),
    ".prisma": "Prisma", ".html": "HTML", ".css": "CSS",
    ".vue": "Vue", ".svelte": "Svelte",
}

_NAME = re.compile(r"(?:[^\W\d]|\$)[\w$]*")
_TOKEN = re.compile(rf"{_NAME.pattern}|\d+|\?\.|::|->|=>|\S")
_NOT_CALLS = frozenset("""
    if else elseif for while switch catch function func fn match do return throw
    try typeof sizeof alignof decltype static_assert import export class new await
    const let var in as default case finally async yield super with when loop
    synchronized using static abstract public private protected typedef void
    interface implements extends operator delete type
""".split())


def _symbol(name, line, end, kind):
    return dict(name=name, line=line, end=end, kind=kind)


def _python(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return [], []
    symbols, calls = [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            symbols.append(_symbol(node.name, node.lineno, node.end_lineno, kind))
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.append((node.func.id, node.func.lineno))
            elif isinstance(node.func, ast.Attribute):
                calls.append((node.func.attr, node.func.end_lineno))
    return symbols, calls


def _after(text, start, closing):
    pos = text.find(closing, start)
    return len(text) if pos < 0 else pos + len(closing)


def _quoted(text, start, quote):
    pos = start + len(quote)
    while pos < len(text):
        if text.startswith(quote, pos):
            return pos + len(quote)
        pos += 2 if text[pos] == "\\" else 1
    return len(text)


def _tokens(text, lang, first):
    """Preserva números de linha inclusive em comentários e literais multilinha."""
    sql, lua = lang == "SQL", lang == "Lua"
    script = lang in ("TypeScript", "JavaScript")
    pos, line, previous = 0, first, ""
    while match := _TOKEN.search(text, pos):
        start = match.start()
        line += text.count("\n", pos, start)
        value = match.group()
        end = match.end()
        if lua and (value == "[" or text.startswith("--", start)):
            opening = re.match(r"(?:--)?\[(=*)\[", text[start:start+64])
            if opening:
                end = _after(text, start + opening.end(), "]" + opening[1] + "]")
            elif value == "-":
                end = _after(text, start, "\n")
        elif (sql and text.startswith("--", start)
              or not sql and not lua and text.startswith("//", start)
              or lang == "PHP" and value == "#" and not text.startswith("#[", start)):
            end = _after(text, start, "\n")
        elif not lua and text.startswith("/*", start):
            end = _after(text, start + 2, "*/")
        elif sql and re.fullmatch(r"\$(?:\w+)?\$", value):
            end = _after(text, end, value)
        elif sql and value in ('"', "`", "["):
            # Nomes delimitados, como "User" ou [Order], também podem ser tabelas.
            end = _after(text, end, "]" if value == "[" else value)
            name = text[start+1:end-1]
            if _NAME.fullmatch(name):
                yield name, line
        elif lang == "Rust" and value == "'" and _NAME.match(text, end) and text[end+1:end+2] != "'":
            pass  # lifetime, por exemplo &'a str
        elif value in ("'", '"', "`"):
            quote = value * 3 if text.startswith(value * 3, start) else value
            end = _quoted(text, start, quote)
            # Um marcador impede que dois identificadores sejam ligados através do literal.
            yield "''", line
            previous = "''"
        elif script and value == "/" and previous in ("=", "(", "return", "=>", ",", ":", "[", "!"):
            # Evite tratar parênteses dentro de regex JS como chamadas.
            end = _quoted(text, start, "/")
        if end == match.end():
            previous = value
            yield value, line
        line += text.count("\n", start, end)
        pos = end


def _pairs(words, lua=False):
    closing = {")": "(", "]": "[", "}": "{"}
    stacks = {k: [] for k in closing.values()}
    blocks, pairs = [], {}
    for i, word in enumerate(words):
        if word in stacks:
            stacks[word].append(i)
        elif word in closing and stacks[closing[word]]:
            start = stacks[closing[word]].pop()
            pairs[start] = i
            pairs[i] = start
        if lua:
            if word in ("function", "if", "do"):
                blocks.append(i)
            elif word == "end" and blocks:
                pairs[blocks.pop()] = i
    return pairs


def _generic_end(words, start):
    """Limite a busca para que comparações com '<' não percorram o arquivo todo."""
    if words[start] != "<":
        return start
    depth = 0
    for i in range(start, min(start + 80, len(words))):
        word = words[i]
        if word in (";", "=", "=>", "/", ""):
            break
        if word == "<":
            depth += 1
        if word == ">":
            depth -= 1
            if depth == 0:
                return i + 1
    return start


def _body(words, pairs, start, *, arrow=False, declaration=False):
    """Salta um tipo de retorno ou modificadores até o começo do corpo."""
    if not declaration and words[start] not in (
            "{", ":", "=>", "async", "const", "noexcept", "throws", "where", "override"):
        return None
    pos = start
    while pos < start + 100:
        word = words[pos]
        if word in ("", ";", "=", "}", ")", "]"):
            return None
        if word == "=>":
            return pos
        if word == "{":
            # Tipos anônimos em TypeScript. Exemplo: função com retorno { n: number }.
            if pos in pairs and words[pairs[pos]+1] in ("{", "=>"):
                pos = pairs[pos] + 1
                continue
            return None if arrow else pos
        pos = pairs.get(pos, pos) + 1 if word in ("[", "(") else pos + 1
    return None


def _end(words, pairs, lines, body):
    if words[body] == "=>":
        body += 1
    if words[body] == "{":
        return lines[pairs.get(body, body)]
    pos = body
    while pos < body + 200 and words[pos] not in ("", ";", "}", ")", ","):
        pos = pairs.get(pos, pos) + 1 if words[pos] in ("(", "[", "{") else pos + 1
        if lines[pos] != lines[pos-1] and words[pos] not in (".", "?."):
            break
    return lines[max(body, pos-1)]


def _initializer(words, pairs, i):
    """Identifica a atribuição, inclusive quando há uma anotação de tipo."""
    pos = i + 1
    if words[pos] == ":" and words[i-1] in ("const", "let", "var", "readonly"):
        pos += 1
        while pos < i + 80 and words[pos] not in ("", ";", "=", "}", "const", "let", "var"):
            pos = pairs.get(pos, pos) + 1 if words[pos] in ("(", "[", "{") else pos + 1
    if words[pos] == "=":
        return pos + 1


def _arrow(words, pairs, arg):
    if words[arg] == "async":
        arg += 1
    if words[arg] == "function":
        arg += 1
        if words[arg] == "(" and arg in pairs:
            return _body(words, pairs, pairs[arg]+1, declaration=True)
        return None
    arg = _generic_end(words, arg)
    if words[arg] == "(" and arg in pairs:
        return _body(words, pairs, pairs[arg]+1, arrow=True)
    if _NAME.fullmatch(words[arg]) and words[arg+1] == "=>":
        return arg + 1
    return None


def _component(words, pairs, pos):
    """Reconhece um componente nomeado com forwardRef ou memo."""
    if words[pos:pos+2] == ["React", "."]:
        pos += 2
    if words[pos] in ("forwardRef", "memo"):
        args = _generic_end(words, pos + 1)
        if words[args] == "(" and args in pairs:
            return pairs[args]


def _program(tokens, lang):
    # Sentinelas permitem olhar o token anterior e os próximos mesmo no fim de um trecho.
    words = ["", ""] + [w for w, _ in tokens] + [""] * 5
    lines = [0, 0] + [n for _, n in tokens] + [tokens[-1][1] if tokens else 1] * 5
    pairs = _pairs(words, lang == "Lua")
    script = lang in ("TypeScript", "JavaScript")
    symbols, calls = [], []
    for i in range(2, len(tokens)+2):
        word, line = words[i], lines[i]
        if not _NAME.fullmatch(word):
            continue
        prev, after = words[i-1], words[i+1]
        if lang == "Go" and prev == "type" and after in ("struct", "interface"):
            if words[i+2] == "{":
                symbols.append(_symbol(word, line, _end(words, pairs, lines, i+2), after))
            continue
        if lang == "Lua" and after == "=" and words[i+2] == "function" and i+2 in pairs:
            symbols.append(_symbol(word, line, lines[pairs[i+2]], "function"))
            continue
        if prev in ("class", "interface", "enum", "struct", "trait", "record", "model", "view"):
            if prev in ("model", "view") and lang != "Prisma":
                continue
            body = _body(words, pairs, i+1, declaration=True)
            if body is not None and words[body] == "{":
                symbols.append(_symbol(word, line, _end(words, pairs, lines, body), prev))
                continue
        if lang == "Prisma":
            continue
        if lang == "TypeScript" and prev == "type" and after == "=":
            symbols.append(_symbol(word, line, _end(words, pairs, lines, i+2), "type"))
            continue
        if script:
            if prev == "<" and words[i-2] in (
                    "", "(", "{", "return", "=>", "=", ">", "?", ":", ",", "&", "|"):
                tag = i
                while words[tag+1] == "." and _NAME.fullmatch(words[tag+2]):
                    tag += 2
                if (words[tag][0].isupper() and words[tag+1] != ","
                        and not (words[tag+1] == ">" and words[tag+2] == "(")):
                    calls.append((words[tag], line))
            field = prev == "." and words[i-2] in ("exports", "module", "this")
            if ((field or prev in ("const", "let", "var", "{", ";", "static", "readonly"))
                    and (value := _initializer(words, pairs, i))):
                if body := _arrow(words, pairs, value):
                    symbols.append(_symbol(word, line, _end(words, pairs, lines, body), "function"))
                    continue
                if end := _component(words, pairs, value):
                    symbols.append(_symbol(word, line, lines[end], "component"))
                    continue
                if words[i-2] == "export" and prev in ("const", "let", "var"):
                    symbols.append(_symbol(word, line, _end(words, pairs, lines, value), "variable"))
                    continue
            if prev == "{" and words[i-2] == "=" and after == "}" and i >= 3:
                prop = words[i-3]
                if prop in ("action", "formAction") or re.fullmatch("on[A-Z]\\w*", prop):
                    calls.append((word, line))
            if after in (".", "?.") and words[i+2] in ("bind", "apply", "call") and words[i+3] == "(":
                calls.append((word, line))
        if word in _NOT_CALLS:
            continue
        left = _generic_end(words, i+1)
        if words[left] == "?.":
            left += 1
        if words[left] != "(" or left not in pairs:
            continue
        right = pairs[left]
        if lang == "Lua":
            start = i
            while words[start-1] in (".", ":") and _NAME.fullmatch(words[start-2]):
                start -= 2
            if words[start-1] == "function" and start-1 in pairs:
                symbols.append(_symbol(word, line, lines[pairs[start-1]], "function"))
            else:
                calls.append((word, line))
            continue
        declared = (prev in ("function", "fn", "func") or
                    prev in ("*", "&") and words[i-2] == "function" or
                    lang == "Go" and prev == ")" and words[pairs.get(i-1, 1)-1] == "func")
        body = _body(words, pairs, right+1, declaration=declared)
        is_method = (lang not in ("Go", "Rust", "PHP")
                     and prev not in ("=", ".", "?.", "->", "return", "new", "await", "(", "!", "?", "if")
                     and body is not None and (words[body] == "{" or lang in ("Dart", "C#")))
        if declared or is_method:
            end = lines[right] if body is None else _end(words, pairs, lines, body)
            symbols.append(_symbol(word, line, end, "function" if declared else "method"))
        elif prev not in ("@", "function", "fn", "func"):
            calls.append((word, line))
    return symbols, calls


def _sql(tokens):
    words = [w.lower() for w, _ in tokens] + [""] * 5
    symbols, calls = [], []
    stop = -1
    for i, word in enumerate(words):
        definition = word in ("table", "view", "function", "procedure") and (
            "create" in words[max(0, i-4):i])
        if not definition and word not in ("from", "join", "update", "into"):
            continue
        pos = i + 1
        if words[pos:pos+3] == ["if", "not", "exists"]:
            pos += 3
        if words[pos+1] == ".":
            pos += 2
        if pos >= len(tokens) or not _NAME.fullmatch(words[pos]):
            continue
        name, line = tokens[pos]
        if definition:
            if pos > stop:
                stop = next((k for k in range(pos, len(tokens)) if words[k] == ";"), len(tokens)-1)
            symbols.append(_symbol(name, line, tokens[stop][1], word))
        else:
            calls.append((name, line))
    return symbols, calls


def _css(tokens):
    words = [w for w, _ in tokens]
    pairs = _pairs(words)
    symbols = []
    start = 0
    for i, word in enumerate(words):
        if word == "{" and i in pairs and words[start] != "@":
            if i == start+1 and _NAME.fullmatch(words[start]):
                symbols.append(_symbol(words[start], tokens[start][1], tokens[pairs[i]][1], "selector"))
            if words[start:start+2] == [":", "root"]:
                symbols.append(_symbol(":root", tokens[start][1], tokens[pairs[i]][1], "selector"))
            for k in range(start, i-1):
                if words[k] in (".", "#") and _NAME.fullmatch(words[k+1]):
                    last = k+1
                    while last+2 < i and words[last+1] == "-" and _NAME.fullmatch(words[last+2]):
                        last += 2
                    name = "".join(words[k:last+1])
                    symbols.append(_symbol(name, tokens[k][1], tokens[pairs[i]][1], "selector"))
        if word in ("{", "}", ";"):
            start = i + 1
    return symbols, []


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.symbols, self.calls = [], []

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        name = re.match(r"<([^\s/>]+)", self.get_starttag_text())
        if name and (name[1][0].isupper() or "-" in name[1]):
            self.calls.append((name[1].split(".")[-1], line))
        for key, value in attrs:
            if key == "id" and value:
                self.symbols.append(_symbol(value, line, line, "id"))

    def handle_data(self, data):
        if self.lasttag not in ("script", "style") or not self.cdata_elem:
            return
        lang = "CSS" if self.lasttag == "style" else "TypeScript"
        symbols, calls = _extract(data, lang, self.getpos()[0])
        self.symbols.extend(symbols)
        self.calls.extend(calls)


def _extract(text, lang, first=1):
    if lang == "Python":
        return _python(text)
    if lang in ("HTML", "Vue", "Svelte"):
        markup = _Markup()
        try:
            markup.feed(text)
            markup.close()
        except (AssertionError, ValueError):
            pass  # Marcação incompleta durante a edição.
        return markup.symbols, markup.calls
    tokens = list(_tokens(text, lang, first))
    if lang == "SQL":
        return _sql(tokens)
    if lang == "CSS":
        return _css(tokens)
    return _program(tokens, lang)


def analyze(path: str, text: str) -> dict:
    """Linhas começam em 1. Referências locais são indícios, sem prova de execução."""
    lang = LANGUAGES.get(PurePath(path).suffix.lower())
    symbols, calls = _extract(text, lang) if lang else ([], [])
    return dict(symbols=sorted(symbols, key=lambda s: s["line"]),
                calls=[dict(name=name, line=line) for name, line in sorted(set(calls), key=lambda p: (p[1], p[0]))])
