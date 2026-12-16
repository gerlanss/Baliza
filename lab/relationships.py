"""Conservative web relationships for the viewer. Never load or execute an app."""
import ast
from collections import defaultdict
from html.parser import HTMLParser
import posixpath as path
import re
from urllib.parse import urlsplit


_JS = (".js", ".cjs", ".mjs")
_WEB = (*_JS, ".css", ".html", ".htm")
_FETCH = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/"""
    r"""|\bfetch\s*\(\s*['"`](/api)(?=[/?#'"`$])"""
    r"""|"(?:\\[\s\S]|[^"\\\r\n])*"|'(?:\\[\s\S]|[^'\\\r\n])*'|`(?:\\.|[^`\\])*`"""
)


class _HTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "script" and fields.get("src"):
            self.refs.append((fields["src"], _JS))
        if (tag == "link" and fields.get("href")
                and "stylesheet" in (fields.get("rel") or "").lower().split()):
            self.refs.append((fields["href"], (".css",)))


def _literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _maps(node):
    """Match route tables such as {'/': ('web/index.html', 'text/html')}."""
    for key, value in zip(node.keys, node.values):
        route = _literal(key)
        if isinstance(value, (ast.Tuple, ast.List)) and value.elts:
            value = value.elts[0]
        filename = _literal(value)
        if route.startswith("/") and filename.endswith(_WEB) and not filename.startswith("/"):
            yield route, filename


def _api_path(node):
    value = _literal(node)
    return value == "/api" or value.startswith("/api/")


def _api_route(node):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr == "startswith" and node.args and _api_path(node.args[0])
    if isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.Eq):
        return _api_path(node.left) or _api_path(node.comparators[0])
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                   and d.func.attr in ("route", "get", "post") and d.args and _api_path(d.args[0])
                   for d in node.decorator_list)
    return False


def _resolve(source, ref, routes, prod):
    try:
        url = urlsplit(ref)
    except ValueError:
        return
    if url.scheme or url.netloc or not url.path or ref.startswith("//"):
        return
    if url.path.startswith("/"):
        mapped = routes.get(url.path)
        if mapped:
            return next(iter(mapped)) if len(mapped) == 1 else None
        candidate = path.normpath(url.path).lstrip("/")
    else:
        candidate = path.normpath(path.join(path.dirname(source), url.path))
    if candidate in prod:
        return candidate


def _source_path(node, name, known):
    """Resolve a local path expression, without importing the web server."""
    if isinstance(node, ast.Name):
        return name if node.id == "__file__" else known.get(node.id)
    if isinstance(node, ast.Call) and node.args and isinstance(node.func, ast.Attribute):
        base = _source_path(node.args[0], name, known)
        if base is not None:
            if node.func.attr == "dirname" and len(node.args) == 1:
                return path.dirname(base)
            if node.func.attr in ("abspath","realpath") and len(node.args)==1:
                return base
            if node.func.attr == "join":
                parts = [_literal(p) for p in node.args[1:]]
                if parts and all(part and not part.startswith("/") for part in parts):
                    return path.normpath(path.join(base,*parts))
    return None


def _served_roots(tree,name):
    known={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            known[node.targets[0].id]=_source_path(node.value,name,known)
    for node in ast.walk(tree):
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Name)
                and node.func.id=='open' and node.args):
            call=node.args[0]
            if (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute)
                    and call.func.attr=='join' and len(call.args)==2 and isinstance(call.args[1],ast.Name)):
                if (base:=_source_path(call.args[0],name,known)) is not None:
                    yield base


def web_links(files, prod, trees):
    routes, handlers, transports = defaultdict(set), set(), set()
    for name, tree in trees.items():
        roots=set(_served_roots(tree,name))
        for node in ast.walk(tree):
            if (isinstance(node,ast.ClassDef) and any(
                    getattr(base,"id",getattr(base,"attr","")) in
                    ("BaseHTTPRequestHandler","SimpleHTTPRequestHandler") for base in node.bases)
                    and any(_api_route(part) for part in ast.walk(node))):
                transports.add(name)
            if _api_route(node):
                handlers.add(name)
            if (isinstance(node,ast.Compare) and isinstance(node.ops[0],ast.In)
                    and isinstance(node.left,ast.Attribute) and node.left.attr=='path'
                    and isinstance(node.comparators[0],(ast.Tuple,ast.List,ast.Set)) and len(roots)==1):
                for value in node.comparators[0].elts:
                    route=_literal(value)
                    if not route.startswith('/') or not route.endswith(_WEB):
                        continue
                    target=path.join(next(iter(roots)),route[1:])
                    if target in prod:
                        routes[route].add(target)
                        yield name,target,"asset"
            if isinstance(node, ast.Dict):
                for route, filename in _maps(node):
                    matches = {path.normpath(path.join(base, filename))
                               for base in (roots or {"", path.dirname(name)})} & prod
                    if len(matches) == 1:
                        target = matches.pop()
                        routes[route].add(target)
                        yield name, target, "asset"
    # A dispatcher may recheck the same path after the HTTP handler has parsed it.
    # In this case the browser talks directly to the transport class.
    if len(transports)==1:
        handlers=transports
    for name in prod:
        if name.endswith((".htm", ".html")):
            html = _HTML()
            try:
                html.feed(files[name])
                html.close()
            except (AssertionError, ValueError):
                continue  # The viewer also runs while a file is being written.
            for ref, extensions in html.refs:
                target = _resolve(name, ref, routes, prod)
                if target and target.endswith(extensions):
                    yield name, target, "asset"
        if (name.endswith(_JS) and len(handlers) == 1
                and any(m[1] for m in _FETCH.finditer(files[name]))):
            yield name, next(iter(handlers)), "http"
