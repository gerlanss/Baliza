"""Referências diretas entre fontes do mesmo índice, sem executar o projeto."""
import ast
from html.parser import HTMLParser
import posixpath
from urllib.parse import unquote, urlsplit

from .portable import _TEST, _WEB


def _modules(paths):
    # Uma pasta por chave permite consultar "from pacote import a, b, ..." em
    # tempo proporcional à lista de nomes, sem procurar em todas as fontes.
    folders = {}
    for path in paths:
        if path.endswith(".py"):
            stem = path[:-3].removesuffix("/__init__")
            folder, _, name = stem.rpartition("/")
            folders.setdefault(folder, {}).setdefault(name, []).append(path)
    return folders


def _resolve(folders, bases, names=(None,)):
    roots = []
    for base in bases:
        folder, _, name = base.rpartition("/")
        modules = folders.get(folder, {}).get(name, ())
        if len(modules) > 1:
            return  # Arquivo e pacote homônimos.
        package = not modules or modules[0].endswith("/__init__.py")
        roots.append((modules, folders.get(base, {}) if package else {}))
    for name in names:
        # O submódulo só substitui o __init__ da própria raiz.
        matches = [p for modules, children in roots for p in children.get(name, modules)]
        if len(matches) == 1:
            yield matches[0]


def _python(path, text, folders):
    if "import" not in text:
        return
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return
    parts = path.split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                base = alias.name.replace(".", "/")
                yield from _resolve(folders, (base, "src/" + base))
        elif isinstance(node, ast.ImportFrom):
            base = (node.module or "").replace(".", "/")
            if node.level:
                if node.level > len(parts):
                    continue
                package = "/".join(parts[:len(parts) - node.level + 1])
                bases = (package + "/" + base if base else package,)
            else:
                bases = (base, "src/" + base)
            yield from _resolve(folders, bases, (alias.name for alias in node.names))


def _local(folder, url, *, base=False):
    url = url.strip()
    try:
        parsed = urlsplit(url)
        path = unquote(parsed.path, errors="strict")
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc or not path or url.startswith("//") or path.startswith("//"):
        return None
    if base and posixpath.basename(path) not in ("", ".", ".."):
        path = posixpath.dirname(path)
    return posixpath.normpath(posixpath.join(folder, path).lstrip("/"))


class _Assets(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.folder = posixpath.dirname(path)
        self.paths = set()
        self.has_base = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "base" and not self.has_base and attrs.get("href"):
            self.has_base = True
            self.folder = _local(self.folder, attrs["href"], base=True)
            return
        if self.folder is None:
            return
        if tag == "script":
            url, extensions = attrs.get("src"), _WEB
        elif tag == "link" and "stylesheet" in (attrs.get("rel") or "").lower().split():
            url, extensions = attrs.get("href"), (".css",)
        else:
            return
        if url and (path := _local(self.folder, url)) and path.lower().endswith(extensions):
            self.paths.add(path)


def _html(path, text):
    parser = _Assets(path)
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):
        pass  # Preserve os apontadores completos antes da marcação inválida.
    return parser.paths


def graph(project) -> dict[str, dict]:
    """Os testes são importadores diretos, separados dos demais consumidores."""
    links = {p: dict(imports=[], used_by=[], tests=[]) for p in sorted(project.records)}
    folders = _modules(links)
    for path, row in links.items():
        targets = {r["path"] for r in project.by_file.get(path, ())}
        if path.endswith(".py"):
            targets.update(_python(path, project.files[path], folders))
        elif path.lower().endswith(".html"):
            targets.update(_html(path, project.files[path]))
        key = "tests" if _TEST.search(path) else "used_by"
        for target in sorted(targets):
            if target in links and target != path:
                row["imports"].append(target)
                links[target][key].append(path)
    return links
