"""Recalcula imports JS/TS de um lote em memória, mantendo a grafia dos módulos."""
from collections import defaultdict
from pathlib import PurePosixPath
import posixpath as pp
import re

from .code_docs import _GENERATED
from .frameworks import _JS, _Source
from .languages import _NAME, _pairs
from .organization import _LEXEME
from .portable import _IGNORED, _WEB, _resolve
from .source_links import _Assets, _local


_EMITTED = {".ts": (".js",), ".tsx": (".js", ".jsx"), ".mts": (".mjs",), ".cts": (".cjs",)}
_LOCAL = re.compile(r"(?:\./|(?:\.\./)+)(?:[\w$@-][\w$@.-]*/)*(?:[\w$@-][\w$@.-]*)?")
_REGEX = re.compile(r"/(?:\\.|[^/\\\[\r\n]|\[(?:\\.|[^\\\]\r\n])*\])+/[a-z]*")
_RESOURCE = {"URL", "Worker", "SharedWorker", "fetch", "readFile", "readFileSync", "mock", "doMock"}
_ASSET = re.compile(r"""['"`]\.\.?/.*\.(?:css|s[ac]ss|less|svg|png|jpe?g|webp|gif|woff2?|json|html|wasm|sql)\b""", re.I)


def _names(files):
    """Além da primeira escolha do índice, retenha os concorrentes de cada grafia."""
    choices = defaultdict(set)
    for path in files:
        stem, ext = pp.splitext(path)
        if ext.lower() not in _WEB:
            continue
        choices[path.casefold()].add(path)
        choices[stem.casefold()].add(path)
        if pp.basename(stem).lower() == "index":
            choices[(pp.dirname(stem) or ".").casefold()].add(path)
        for ending in _EMITTED.get(ext.lower(), ()):
            choices[stem.casefold()+ending].add(path)
    return choices


def _tokens(text):
    """Posições dos literais originais. Comentários e regex não contêm declarações."""
    words, offsets = [""], [0]
    pos = 0
    while match := _LEXEME.search(text, pos):
        word, pos = match[0], match.end()
        if word.startswith(("//", "/*", "<!--")):
            continue
        if word == "/" and words[-1] in {"=", "(", "return", "=>", ",", ":", "[", "!"}:
            pattern = _REGEX.match(text, match.start())
            if not pattern:
                raise ValueError("expressão regular ambígua")
            word, pos = "regex", pattern.end()
        if word in {"'", '"', "`"} or len(words) >= 120000:
            raise ValueError("fonte incompleta ou extensa demais para reescrever imports")
        if (word.startswith("`") and "${" in word and (word.count("${") > word.count("}")
                or re.search(r"\b(?:import|require|__dirname|__filename)\b", word))):
            raise ValueError("dependência em interpolação de texto")
        words.append(word)
        offsets.append(match.start())
    return words + [""]*6, offsets


def _quoted(word):
    return word.startswith(("'", '"'))


def _static(words, pairs, i):
    """Forma lateral, default, nomes, namespace e reexportações, inclusive import type."""
    importing = words[i] == "import"
    j = i+1
    if importing and _quoted(words[j]):
        return j
    if words[j] == "type" and words[j+1] not in {",", "from"}:
        j += 1
    if importing and _NAME.fullmatch(words[j]):
        j += 1
        if words[j:j+2] == ["=", "require"]:
            return
        j += int(words[j] == ",")
    if words[j] == "{":
        if j not in pairs:
            raise ValueError("lista de imports incompleta")
        j = pairs[j]+1
    elif words[j] == "*":
        j += 3 if words[j+1] == "as" else 1
    if words[j] == "from" and _quoted(words[j+1]):
        return j+1
    if importing:
        raise ValueError("forma de import não reconhecida")


def _references(text, moving):
    words, offsets = _tokens(text)
    pairs = _pairs(words)
    for i in range(1, len(offsets)):
        word, nxt = words[i:i+2]
        if moving and (word in {"__dirname", "__filename"} or
                       word == "module" and nxt == "." and words[i+2] in {"path", "paths", "filename"}
                       or _ASSET.match(word)):
            raise ValueError("módulo sensível ao diretório de execução")
        if word == "import" and nxt == ".":
            if moving or words[i+3] == "." and words[i+4] in {"glob", "globEager", "resolve"}:
                raise ValueError("resolução baseada em import.meta")
            continue
        if word in {"import", "export"} and nxt != "(":
            if words[i-1] in {".", "?."} or nxt == ":":
                continue
            j = _static(words, pairs, i)
            if j:
                yield offsets[j], words[j][1:-1], words[i-1] != ">"
        elif words[i:i+3] == ["require", ".", "resolve"]:
            if words[i+3] != "(" or not _quoted(words[i+4]) or words[i+5] != ")":
                raise ValueError("resolução calculada de dependência")
            yield offsets[i+4], words[i+4][1:-1], False
        elif word in {"require", "import"}:
            if nxt != "(" or not _quoted(words[i+2]) or words[i+3] != ")":
                raise ValueError("dependência calculada ou require indireto")
            direct = word == "require" and words[i-1] not in {".", "?.", "function", ">"}
            yield offsets[i+2], words[i+2][1:-1], direct
        elif word in _RESOURCE and nxt == "(" and words[i+2].startswith(("'", '"', "`")):
            yield offsets[i+2], words[i+2][1:-1], False


class _HTML(_Assets):
    """Inclua pré-carregamento, base local e imports em scripts embutidos."""
    import_map = False

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        props = dict(attrs)
        if tag == "script":
            self.import_map = (props.get("type") or "").lower() == "importmap"
            if self.folder is not None and props.get("src"):
                if path := _local(self.folder, props["src"]):
                    self.paths.add(path)
        if tag == "link" and self.folder is not None and props.get("href"):
            if (props.get("rel") or "").lower() in {"preload", "modulepreload"}:
                if path := _local(self.folder, props["href"]):
                    self.paths.add(path)

    def handle_data(self, data):
        if self.cdata_elem == "script" and self.folder is not None:
            if self.import_map:
                for url in re.findall(r'"\s*:\s*"([^"]+)"', data):
                    if path := _local(self.folder, url):
                        self.paths.add(path)
                return
            for _, source, _ in _references(data, False):
                if path := _local(self.folder, source):
                    self.paths.add(path)


def _configured(text, stems):
    for name in re.findall(r"[\w$@.-]+(?:/[\w$@.-]+)*", _Source(text).text):
        stem, ext = pp.splitext(pp.basename(name))
        if ("/" in name or ext in _WEB) and stem.casefold() in stems:
            return True


def _relative(folder, base):
    value = pp.relpath("/"+base, "/"+folder)
    if value in {".", ".."}:
        return value + "/"
    return value if value.startswith("../") else "./"+value


def _replacement(path, source, static, moves, project, future, old, new, stems):
    """Verifique o mesmo destino nos dois instantâneos sem mudar a extensão escrita."""
    if source.startswith(("https://", "http://", "data:")):
        return
    if "\\" in source or "%" in source:
        raise ValueError(f"caminho com escape em {path}")
    if not source.startswith(("./", "../")):
        target, local = _resolve(project.files, project.aliases, path, source)
        after, _ = _resolve(future, project.aliases, path, source)
        name = pp.basename(re.split(r"[?#]", source, 1)[0]).casefold()
        if (target in moves or after in moves.values() or name in stems or pp.splitext(name)[0] in stems
                or path in moves and (local or source in {".", ".."} or source.startswith(("/", "~", "#", "@/")))):
            raise ValueError(f"alias ou caminho não relativo em {path}")
        return
    base = pp.normpath(pp.join(pp.dirname(path), re.split(r"[?#]", source, 1)[0]))
    options = old.get(base.casefold(), set())
    target, _ = _resolve(project.files, {}, path, source)
    if path not in moves and target not in moves and options == new.get(base.casefold(), set()):
        return
    if not static or not _LOCAL.fullmatch(source):
        raise ValueError(f"dependência dinâmica ou de recurso em {path}")
    if not target or options != {target} or pp.splitext(target)[1] not in _JS:
        raise ValueError(f"import relativo ausente ou ambíguo em {path}")
    destination = moves.get(target, target)
    if target in moves:
        base = pp.join(pp.dirname(destination), pp.basename(base))
    owner = moves.get(path, path)
    result = _relative(pp.dirname(owner), base)
    if source.endswith("/") and not result.endswith("/"):
        result += "/"
    if new.get(base.casefold()) != {destination} or _resolve(future, {}, owner, result)[0] != destination:
        raise ValueError(f"resolução alterada após mover {path}")
    return result


def _layout(project, moves):
    if project.skipped:
        raise ValueError("índice parcial para mover módulos")
    occupied = {p.casefold() for p in project.files}
    stems = set()
    for path, target in moves.items():
        src, dst = PurePosixPath(path), PurePosixPath(target)
        if (path not in project.files or src.suffix not in _JS or src.stem.lower() == "index"
                or path.endswith((".d.ts", ".d.mts", ".d.cts", ".min.js"))
                or str(src) != path or str(dst) != target or src.name != dst.name
                or src.parent not in dst.parent.parents or src.is_absolute()
                or not all(re.fullmatch(r"[\w@-][\w@.-]*", s) and s.lower() not in _IGNORED
                           for s in dst.parts)
                or target.casefold() in occupied or _GENERATED.search(project.files[path][:1024])):
            raise ValueError(f"origem ou destino inadequado para mover {path}")
        occupied.add(target.casefold())
        stems.add(src.stem.casefold())
    return stems


def rewrite(project, moves: dict[str, str]) -> dict[str, str]:
    """Somente textos alterados, pelas chaves originais. Não modifica o Project."""
    if not moves:
        return {}
    stems = _layout(project, moves)
    future = {moves.get(p, p) for p in project.files}
    old, new = _names(project.files), _names(future)
    changed = {}
    for path, text in project.files.items():
        ext = pp.splitext(path)[1].lower()
        if ext == ".html":
            parser = _HTML(path)
            try:
                parser.feed(text)
                parser.close()
            except AssertionError as exc:
                raise ValueError(f"HTML incompleto em {path}") from exc
            if any(old.get(p.casefold()) != new.get(p.casefold()) for p in parser.paths):
                raise ValueError(f"HTML carrega um módulo movido em {path}")
        if pp.basename(path) in {"package.json", "tsconfig.json", "jsconfig.json"} and _configured(text, stems):
            raise ValueError(f"referência a módulo na configuração em {path}")
        if ext not in _WEB or path not in moves and not re.search(
                r"import|export|require|URL|Worker|[mM]ock|fetch|readFile", text):
            continue
        parts, cursor = [], 0
        for offset, source, static in _references(text, path in moves):
            value = _replacement(path, source, static, moves, project, future, old, new, stems)
            if value is None or value == source:
                continue
            if ext not in _JS or _GENERATED.search(text[:1024]):
                raise ValueError(f"consumidor não editável em {path}")
            parts.extend((text[cursor:offset+1], value))
            cursor = offset+1+len(source)
        if parts:
            changed[path] = "".join(parts) + text[cursor:]
    return changed
