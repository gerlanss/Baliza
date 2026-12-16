"""Referências locais em comentários manuais. Só consulta os arquivos do índice."""
import ast
import io
import posixpath
import re
import tokenize

from .frameworks import _JS, _TRIVIA
from .languages import LANGUAGES
from .organization import _GENERATED, _MAX_CHARS
from .portable import _IGNORED


_EXT = re.compile(r"\.(?:" + "|".join(ext[1:] for ext in LANGUAGES) + r")\b", re.I)
_PATH = re.compile(r"\w[\w.-]*(?:/\w[\w.-]*)*")
_GENERATED_PATH = re.compile(r"(?:^|[/_.-])(?:generated|gen|min)(?:[/_.-]|$)|\.d\.[mc]?ts$", re.I)
_SECTION = re.compile(r"\b(?:exemplos?|examples?|usage|sample|comandos?|commands?)\s*:\s*$", re.I)
_EXAMPLE = re.compile(
    r"\b(?:exemplos?|examples?|usage|sample|e\.g|comando|command)\b|\bex\.|>>>|://|"
    r"(?:^|\s)(?:--?\w+|\$)(?:\s|$)|"
    r"(?:^|[\s$>])(?:python[\d.]*|py|pytest|node|npm|npx|pnpm|yarn|bash|sh|git|"
    r"curl|wget|cat|cp|mv|rm|cd|run|execute)\s", re.I)
_ROOT = re.compile(r"\b(?:veja|consulte|ver|arquivo|fonte|chamad[oa]|usa|testes?|"
                   r"see|file|source|tests?|refer to|called by|used by|uses|imports?)\b", re.I)
_LIMIT = 256


def _safe(path):
    return (len(path) <= 112 and ".." not in path and _PATH.fullmatch(path)
            and not _GENERATED_PATH.search(path) and not _IGNORED.intersection(path.lower().split("/")))


def _generated(text):
    return (_GENERATED.search(text[:1024]) or "sourceMappingURL=" in text
            or re.search(r"auto[- ]?generated|generated (?:file|by)", text[:1024], re.I))


def _python(text):
    # O AST distingue docstrings de dados. Os tokens preservam linhas e escapes literais.
    docs = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node, clean=False):
                value = node.body[0].value
                docs[value.lineno] = value.col_offset
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        line, column = token.start
        if token.type == tokenize.COMMENT:
            yield line, token.string[1:]
        elif token.type == tokenize.STRING and line in docs:
            if len(token.line[:column].encode()) == docs[line]:
                del docs[line]
                yield line, token.string.lstrip("urUR").strip("'\"")


def _script(text):
    line, last = 1, 0
    for match in _TRIVIA.finditer(text):
        token = match[0]
        if token.startswith("//") or token.startswith("/*") and token.endswith("*/"):
            line += text.count("\n", last, match.start())
            last = match.start()
            yield line, token[2:] if token.startswith("//") else token[2:-2]


def _references(notes):
    fenced, example, previous = False, False, -1
    for first, note in notes:
        if "baliza:links" in note or "baliza:doc" in note:
            continue
        if first > previous + 1:
            fenced = example = False
        for line, part in enumerate(note.split("\n"), first):
            previous = line
            if "~~~" in part or "```" in part:
                fenced = not fenced
                continue
            if not part.strip(" \t\r*"):
                example = False
            elif len(part) <= 1024 and _SECTION.search(part):
                example = True
            if fenced or example or len(part) > 1024 or not _EXT.search(part) or _EXAMPLE.search(part):
                continue
            # Delimitadores inteiros impedem aproveitar o sufixo de uma URL, glob ou caminho absoluto.
            explicit = bool(_ROOT.search(part))
            for token in part.split():
                ref = token.lstrip("(`").rstrip(".,;:)`")
                if posixpath.splitext(ref)[1].lower() in LANGUAGES:
                    yield line, ref, explicit


def _target(path, ref, explicit, folders, current, removed):
    folder = posixpath.dirname(path)
    if ref.startswith(("./", "../")):
        if not _safe(re.sub(r"^(?:\./|(?:\.\./)+)", "", ref)):
            return
        ref = posixpath.normpath(posixpath.join(folder, ref))
    elif folder:
        sibling = posixpath.join(folder, ref)
        if sibling.casefold() in current:
            return
        if removed is not None and sibling in removed:
            if ref in removed or ref.casefold() in current:
                return
            ref = sibling
        elif removed is None and posixpath.dirname(sibling) in folders:
            return  # Nome solto pode ser relativo à raiz ou ao arquivo.
    elif removed is None and "/" not in ref and not explicit:
        return
    if not _safe(ref) or ref.casefold() in current:
        return
    if removed is not None:
        return ref if ref in removed else None
    if posixpath.dirname(ref) in folders:
        return ref


def stale(project, prior=None):
    """Com histórico, só aponte destinos efetivamente removidos. Nunca altere o texto."""
    if project.skipped or prior is not None and prior.skipped:
        return []
    removed = None
    names = set()
    if prior is not None:
        removed = {p for p in prior.files.keys()-project.files.keys()
                   if _safe(p) and not _generated(prior.files[p])}
        if not removed:
            return []
        if len(removed) <= 8:
            names = {posixpath.basename(p) for p in removed}
    current = {p.casefold() for p in project.files}
    folders = {""}
    if removed is None:
        for path in project.files:
            parent = posixpath.dirname(path)
            while parent not in folders:
                folders.add(parent)
                parent = posixpath.dirname(parent)
    hits = set()
    for path in sorted(project.records):
        ext = posixpath.splitext(path)[1].lower()
        text = project.files[path]
        if (ext not in _JS | {".py"} or not _safe(path) or len(text) > _MAX_CHARS
                or ext in _JS and "//" not in text and "/*" not in text
                or names and not any(name in text for name in names)
                or not _EXT.search(text) or _generated(text)):
            continue
        try:
            notes = _python(text) if ext == ".py" else _script(text)
            for line, ref, explicit in _references(notes):
                missing = _target(path, ref, explicit, folders, current, removed)
                if missing:
                    hits.add((path, line, missing))
                    if len(hits) >= _LIMIT:
                        break
        except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
            continue
        if len(hits) >= _LIMIT:
            break
    return [dict(path=p, line=n, missing=m) for p, n, m in sorted(hits)]
