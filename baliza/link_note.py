"""Uma referência de navegação no topo da fonte, reversível sem ler o disco."""
import ast
from codecs import BOM_UTF8
from hashlib import sha256
from itertools import product
from pathlib import PurePosixPath
import re

from .code_docs import _GENERATED, _declarations
from .languages import LANGUAGES
from .manifest import START, END


_GROUPS = (("imports", "Uses"), ("used_by", "Used by"), ("tests", "Tests"))
_LIMIT = 180
_MARK = re.compile(r"baliza[ \t]*:[ \t]*links|(?:#|//) [\w:-]+\[[a-f0-9]{12}\] (?:Uses|Used by|Tests) ", re.I)
_PATH = re.compile(r"[\w./@+()\[\]-]+")
_SKIP = re.compile(r"(?:^|[/_.-])(?:generated|gen|pb2|min|vendor|dist|build)(?:[/_.-]|$)", re.I)
_COOKIE = re.compile(r"^[ \t]*#.*?coding[:=][ \t]*([-\w.]+)")
_DIRECTIVE = re.compile(
    r"""(?:///[ \t]*<(?:reference|amd-\w+)\b.*|//[ \t]*@ts-(?:no)?check\b.*|"""
    r"""(['"])use [\w -]+\1[ \t]*(?:;[ \t]*)?(?://.*)?)""")


def _safe(path):
    return (isinstance(path, str) and bool(_PATH.fullmatch(path))
            and ".." not in path and not path.startswith("-") and not _GENERATED.search(path)
            and all(part and part != "." for part in path.split("/"))
            and PurePosixPath(path).suffix.lower() in LANGUAGES)


def _line(prefix, body):
    checksum = sha256(body.encode("utf-8")).hexdigest()[:12]
    return f"{prefix} baliza:links[{checksum}] {body}"


def _render(prefix, path, links):
    # Até 27 combinações. Prefira cobrir cada direção antes de repetir uma.
    options = []
    for key, label in _GROUPS:
        names = {p for p in links.get(key, ()) if p != path and _safe(p) and len(p) <= _LIMIT}
        short = sorted(names, key=lambda p: (len(p), p))[:2]
        options.append([""] + [label + " " + ", ".join(short[:i+1]) for i in range(len(short))])
    budget = _LIMIT - len(_line(prefix, ""))
    best, score = "", (0, 0, 0)
    for choice in product(*options):
        groups = [group for group in choice if group]
        body = " | ".join(groups)
        rank = len(groups), body.count(","), -len(body)
        if len(body) <= budget and rank > score:
            best, score = body, rank
    return _line(prefix, best) if best else ""


def _extract(text, prefix):
    match = _MARK.search(text)
    if not match:
        return text, None
    start = text.rfind("\n", 0, match.start()) + 1
    end = text.find("\n", match.end())
    line = text[start:end].removesuffix("\r")
    body = line.partition("] ")[2]
    if (end < 0 or _MARK.search(text, match.end()) or not body or len(line) > _LIMIT
            or line != _line(prefix, body)):
        raise ValueError("comentário de vínculos editado, ambíguo ou duplicado")
    # Um hash válido, por si só, não exclui código após um separador Unicode.
    old = {}
    for group in body.split(" | "):
        for key, label in _GROUPS:
            if group.startswith(label + " "):
                old[key] = group[len(label)+1:].split(", ")
    if _render(prefix, "", old) != line:
        raise ValueError("formato inesperado do comentário de vínculos")
    return text[:start] + text[end+1:], start


def _position(text, python):
    """Não separe comentários de escopo local da instrução que eles modificam."""
    lines = text.split("\n")
    i = int(text.startswith("#!"))
    if python:
        for number, line in enumerate(lines[:2]):
            if line.strip() and not line.lstrip().startswith("#"):
                break
            if match := _COOKIE.match(line):
                if match[1].lower().replace("_", "-") not in {"utf-8", "utf8", "utf-8-sig"}:
                    raise ValueError("a fonte precisa estar em UTF-8")
                i = number + 1
        if START in text or END in text:
            if (text.count(START) != 1 or text.count(END) != 1 or i >= len(lines)
                    or lines[i].removesuffix("\r") != START):
                raise ValueError("cabeçalho de arquitetura ambíguo")
            while i < len(lines) and lines[i].removesuffix("\r") != END:
                if not lines[i].startswith("#"):
                    raise ValueError("cabeçalho de arquitetura inválido")
                i += 1
            i += 1
    else:
        for number in range(i, len(lines)):
            line = lines[number].strip()
            if _DIRECTIVE.fullmatch(line):
                i = number + 1
            elif line and not line.startswith("//"):
                break
    if i >= len(lines):
        raise ValueError("cabeçalho sem quebra de linha final")
    return sum(len(line) + 1 for line in lines[:i])


def _validate(data, result, text, language):
    try:
        if language == "Python":
            before = ast.parse(data)
            compile(before, "<baliza>", "exec", dont_inherit=True)
            if data != result and ast.dump(before) != ast.dump(ast.parse(result)):
                raise ValueError("o comentário alteraria a estrutura Python")
        else:
            # A mesma verificação lexical usada para os rodapés do Baliza.
            tuple(_declarations(text, language))
    except (SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("código inválido ou complexo demais para anotar") from exc


def update(path: str, data: bytes, links: dict, *, remove=False) -> bytes:
    """Renderize só os caminhos fornecidos pelo grafo do projeto."""
    language = LANGUAGES.get(PurePosixPath(path).suffix.lower())
    if (language not in {"Python", "JavaScript", "TypeScript"} or not _safe(path)
            or _SKIP.search(path) or path.lower().endswith((".d.ts", ".d.mts", ".d.cts"))):
        raise ValueError("fonte incompatível com comentários de vínculos")
    python = language == "Python"
    prefix = "#" if python else "//"
    text, old = _extract(data.decode("utf-8-sig"), prefix)
    if (re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f\u2028\u2029]|\r(?!\n)", text)
            or _GENERATED.search(text[:1024])
            or re.search(r"auto[- ]?generated|generated (?:file|by)", text[:1024], re.I)
            or re.search(r"sourceMappingURL\s*=", text, re.I)
            or not python and any(len(line) > 4096 for line in text.split("\n"))):
        raise ValueError("fonte binária, gerada ou minificada")
    position = _position(text, python)
    if old is not None and old != position:
        raise ValueError("comentário de vínculos fora da posição segura")
    note = "" if remove else _render(prefix, path, links)
    newline = "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"
    updated = text[:position] + note + newline + text[position:] if note else text
    result = updated.encode("utf-8-sig" if data.startswith(BOM_UTF8) else "utf-8")
    _validate(data, result, text, language)
    return result
