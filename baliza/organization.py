"""Sinais de repetição entre arquivos. O índice guarda assinaturas, nunca o corpo das expressões."""
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from .code_docs import _GENERATED
from .frameworks import _JS, _TRIVIA
from .languages import _NAME, _TOKEN, _arrow, _body, _initializer, _pairs


_SKIP = re.compile(r"(?:^|[/_.-])(?:fixtures?|mocks?|migrations?|generated|vendor|tests?|spec|e2e)(?:[/_.-]|$)", re.I)
_LEXEME = re.compile(_TRIVIA.pattern + "|" + _TOKEN.pattern)
_CODE = re.compile(r"[\w.-]{1,64}")
_MAX_CHARS = 256 * 1024
_MAX_FACTS = 96
_MAX_FIELDS = 32


def _digest(*parts):
    return sha256(json.dumps(parts, separators=(",", ":")).encode("ascii")).hexdigest()


def _name(word):
    return len(word) <= 80 and _NAME.fullmatch(word)


def _domain(values, *, union=False):
    """Uma lista ordenada difere do mesmo conjunto de alternativas em um tipo."""
    if (not (2 if union else 3) <= len(values) <= _MAX_FIELDS
            or not all(isinstance(v, str) and _CODE.fullmatch(v) for v in values)
            or len(set(values)) != len(values) or max(map(len, values)) < 3):
        return None
    return _digest("union", sorted(values)) if union else _digest("list", values)


def _strings(words):
    # Sem interpolações, escapes, spreads ou expressões calculadas.
    if not all(len(w) >= 3 and w[0] in "'\"" and w[0] == w[-1] for w in words):
        return []
    return [w[1:-1] for w in words]


def _python(text, put):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and len(node.bases) == 1 and not node.keywords:
            base = node.bases[0]
            if (getattr(base, "id", None) == "TypedDict" or getattr(base, "attr", None) == "TypedDict"):
                if 3 <= len(node.body) <= _MAX_FIELDS and all(
                        isinstance(prop, ast.AnnAssign) and isinstance(prop.target, ast.Name)
                        and isinstance(prop.annotation, ast.Name) for prop in node.body):
                    fields = sorted((prop.target.id, prop.annotation.id) for prop in node.body)
                    put("type", node.name, node.lineno, _digest("typed_dict", fields),
                        not node.name.startswith("_"), [name for name, _ in fields])
            continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        else:
            continue
        seq = node.value
        if (not isinstance(target, ast.Name) or not isinstance(seq, (ast.Tuple, ast.List))
                or len(seq.elts) > _MAX_FIELDS or not all(isinstance(x, ast.Constant) for x in seq.elts)):
            continue
        put("list", target.id, node.lineno, _domain([x.value for x in seq.elts]), target.id.isupper())


def _fields(words, lines, start, end):
    """Somente propriedades de tipo simples. Ordem, espaços e delimitadores são irrelevantes."""
    fields = {}
    pos = start + 1
    if end - pos > 420:
        return
    while pos < end:
        readonly = words[pos] == "readonly"
        pos += int(readonly)
        name = words[pos]
        if not _name(name) or name in fields:
            return
        pos += 1
        optional = words[pos] == "?"
        pos += int(optional)
        if words[pos] != ":" or not _name(words[pos+1]):
            return
        first = pos + 1
        pos += 2
        while words[pos:pos+2] == ["[", "]"]:
            pos += 2
        fields[name] = readonly, optional, words[first:pos]
        if words[pos] in {";", ","}:
            pos += 1
        elif pos < end and lines[pos] == lines[pos-1]:
            return
    if 3 <= len(fields) <= _MAX_FIELDS:
        return fields


def _keys(words, pairs, start):
    """Chaves literais ou abreviadas de um objeto, sem inferir tipos pelo valor."""
    end = pairs.get(start)
    if not end or end - start > 500:
        return []
    names = set()
    pos = start + 1
    while pos < end:
        name = words[pos]
        if not _name(name) or name in names:
            return []
        names.add(name)
        pos += 1
        if words[pos] == ":":
            while pos < end and words[pos] != ",":
                pos = pairs.get(pos, pos) + 1 if words[pos] in ("(", "[", "{") else pos + 1
        elif words[pos] not in {",", "}"}:
            return []
        pos += 1
    return sorted(names) if 2 <= len(names) <= _MAX_FIELDS else []


def _returned(words, lines, pairs, body):
    """Único retorno direto. Saltar funções internas, argumentos e blocos condicionais."""
    if words[body] == "=>":
        body += 1
        if words[body:body+2] == ["(", "{"] and pairs.get(body+1) == pairs.get(body, 0)-1:
            return _keys(words, pairs, body+1)
    if words[body] != "{" or body not in pairs:
        return []
    pos, end = body+1, pairs[body]
    if end - body > 4096:
        return []
    result = None
    while pos < end:
        if words[pos] == "return":
            if result is not None or words[pos+1] != "{" or lines[pos] != lines[pos+1]:
                return []
            result = _keys(words, pairs, pos+1)
        pos = pairs.get(pos, pos)+1 if words[pos] in ("(", "[", "{") else pos+1
    return result or []


def _conversion(words, pairs, i):
    """Conversão de coleção em objetos com a mesma operação e a mesma forma."""
    if words[i-1] != "." or not _name(words[i-2]) or words[i+1] != "(":
        return
    pos = i+2
    arg = words[pos+1] if words[pos] == "(" else words[pos]
    if not _name(arg):
        return
    pos += 3 if words[pos:pos+3] == ["(", arg, ")"] else 1
    if words[pos:pos+3] != ["=>", "(", "{"]:
        return
    obj = pos+2
    end = pairs.get(obj, obj)
    if not 12 <= end-obj <= 100 or pairs.get(i+1) != end+2:
        return
    names = _keys(words, pairs, obj)
    if not names:
        return
    shape = words[obj:end+1]
    if not any(w in {"Number", "String", "Boolean", "parseInt", "parseFloat"} and shape[j+1] == "("
               for j,w in enumerate(shape[:-1])):
        return
    # A coleção indexada pode mudar (ex. seleção atual e seleção anterior).
    for j in range(1, len(shape)-3):
        if shape[j+1:j+4] == ["[", arg, "]"] and _name(shape[j]):
            shape[j] = "$input"
        elif shape[j] == arg and shape[j-1] != "." and shape[j+1] not in {":", ",", "}"}:
            shape[j] = "$param"
    return _digest("map", names, shape)


def _script(text, put):
    words, lines = ["", ""], [0, 0]
    last, line = 0, 1
    for m in _LEXEME.finditer(text):
        token = m[0]
        if token.startswith(("//", "/*", "<!--")):
            continue
        if len(words) > 40000:
            return
        line += text.count("\n", last, m.start())
        last = m.start()
        words.append(token)
        lines.append(line)
    pairs = _pairs(words)
    words.extend([""]*6)
    lines.extend([lines[-1]]*6)
    for i in range(2, len(words)-6):
        word, name, exported = words[i], words[i+1], words[i-1] == "export"
        if word == "map":
            put("map", words[i-2]+".map", lines[i], _conversion(words, pairs, i))
            continue
        if word not in {"type", "interface", "const", "let", "var", "function"} or not _name(name):
            continue
        if word in {"type", "interface"}:
            start = i+2
            if word == "type":
                if words[start] != "=":
                    continue
                start += 1
            if words[start] == "{" and start in pairs:
                end = pairs[start]
                if words[end+1] in {"&", "|", "["}:
                    continue
                fields = _fields(words, lines, start, end)
                if fields:
                    put("type", name, lines[i], _digest("fields", sorted(fields.items())), exported,
                        sorted(fields) if not any(v[1] for v in fields.values()) else [])
            elif word == "type":
                pos = start + int(words[start] == "|")
                first = pos
                while words[pos+1] == "|" and pos-first < 2*_MAX_FIELDS:
                    pos += 2
                if words[pos+1] in {"", ";", "}"} or lines[pos+1] > lines[pos]:
                    put("type", name, lines[i], _domain(_strings(words[first:pos+1:2]), union=True), exported)
            continue
        if word == "function":
            if words[i+2] != "(" or i+2 not in pairs:
                continue
            body = _body(words, pairs, pairs[i+2]+1, declaration=True)
        else:
            start = _initializer(words, pairs, i+1)
            if start is None:
                continue
            if words[start] == "[" and start in pairs:
                stop = pairs[start]
                if stop-start <= 2*_MAX_FIELDS+1 and words[stop+1] not in {".","["}:
                    raw = words[start+1:stop]
                    if all(c == "," for c in raw[1::2]):
                        put("list", name, lines[i], _domain(_strings(raw[::2])), exported)
                continue
            body = _arrow(words, pairs, start)
        if body is not None:
            names = _returned(words, lines, pairs, body)
            if len(names) >= 3:
                put("return", name, lines[i], _digest("keys", names), exported, names)


def facts(path, text):
    """Dados locais serializáveis. O vínculo entre módulos é refeito a partir dos imports."""
    suffix = PurePosixPath(path).suffix.lower()
    if (suffix not in _JS | {".py"} or len(text) > _MAX_CHARS or _SKIP.search(path)
            or path.endswith((".d.ts", ".d.cts", ".d.mts")) or _GENERATED.search(text[:1024])):
        return {}
    result = defaultdict(list)
    def put(kind, name, line, signature, exported=False, fields=None):
        if not signature or len(result[kind]) >= _MAX_FACTS or len(name) > 84:
            return
        result[kind].append(dict(name=name, line=line, signature=signature,
                                 exported=exported, fields=fields or []))
    if suffix == ".py":
        if "[" in text or "(" in text:
            _python(text, put)
    elif any(tag in text for tag in ("const", "let ", "var ", "type ", "interface ", "return", ".map")):
        _script(text, put)
    return dict(result)


def _ref(path, fact):
    return dict(path=path, name=fact["name"], line=fact["line"])


def _issue(rule, signature, primary, peers, note, high):
    key = _digest(rule, signature, sorted((row["path"], row["name"]) for row in [primary, *peers]))
    return dict(rule=rule, path=primary["path"], line=primary["line"], note=note,
                related=peers[:8], key=key, confidence="high" if high else "medium")


def _duplicates(kind, signature, members):
    # Preferir a declaração exportada como referência e apontar para a cópia local.
    ordered = sorted(members, key=lambda item: (not item[1]["exported"], item[0], item[1]["name"], item[1]["line"]))
    anchor, other = ordered[0], ordered[1]
    peers = [_ref(*anchor)] + [_ref(*m) for m in ordered[2:]]
    path, original = anchor
    name, target = other[1]["name"], original["name"]
    high = original["exported"]
    if kind == "type":
        rule = "tipo_duplicado"
        note = f"{name} repete o tipo {target} de {path}. Avalie compartilhar a definição."
        high = high and name == target
    elif kind == "list":
        rule = "lista_duplicada"
        note = f"{name} repete a sequência de {target} em {path}. Avalie usar uma lista comum."
    else:
        rule = "transformacao_repetida"
        note = f"{name} repete uma conversão em {len(members)} locais. Avalie extrair um adaptador comum."
        high = len(members) >= 3
    return _issue(rule, signature, _ref(*other), peers, note, high)


def audit(project):
    """Agrupa por assinatura e limita a comparação de projeções às chamadas resolvidas."""
    groups = defaultdict(list)
    local, returned = {}, {}
    for path, record in project.records.items():
        facts_ = record.get("organization")
        if facts_ is None:
            facts_ = facts(path, project.files[path])
        family = "py" if path.endswith(".py") else "js"
        for kind in ("type", "list", "map"):
            for item in facts_.get(kind, ()):
                # Formas pequenas ou uniões só coincidem se também tiverem o mesmo nome.
                label = item["name"] if kind == "type" and len(item["fields"]) < 4 else ""
                groups[family, kind, item["signature"], label].append((path, item))
        for row in facts_.get("return", ()):
            returned[path,row["name"]] = row
        for row in facts_.get("type", ()):
            if row["fields"] and not row["exported"]:
                local.setdefault(path, []).append(row)

    issues, repeated = [], set()
    for (_, kind, signature, _), members in groups.items():
        if len(members) < 2:
            continue
        issues.append(_duplicates(kind, signature, members))
        if kind == "type":
            repeated.update((path, row["name"]) for path, row in members)
    for path, types in local.items():
        seen = set()
        for call in project.outgoing.get(path, ()):
            ref = call["path"], call["name"]
            if ref in seen or ref[0] == path or ref not in returned:
                continue
            seen.add(ref)
            origin = returned[ref]
            for t in types:
                if ((path, t["name"]) in repeated or not origin["name"].endswith(t["name"])
                        or not set(t["fields"]).issubset(origin["fields"])):
                    continue
                note = (f"{t['name']} replica {len(t['fields'])} campos de {origin['name']} em {ref[0]}. "
                        "Avalie derivar o tipo do retorno.")
                issues.append(_issue("tipo_repetido", t["signature"], _ref(path, t), [_ref(ref[0], origin)],
                                     note, False))
    return sorted(issues, key=lambda row: (row["confidence"]!="high", row["rule"], row["path"], row["line"]))
