"""Static framework and route signals. Never imports or executes the project."""
import ast
from bisect import bisect_left
import json
from pathlib import PurePosixPath
import re
import tomllib


_JS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}
_CPP = {".cpp", ".cc", ".cxx", ".h", ".hpp"}
_HTTP = "GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS"
_PACKAGES = {
    "next": "Next.js", "react": "React", "react-dom": "React", "react-router": "React Router",
    "react-router-dom": "React Router", "vite": "Vite", "@vitejs/plugin-react": "Vite",
    "@angular/core": "Angular", "@angular/router": "Angular", "@sveltejs/kit": "SvelteKit",
    "nuxt": "Nuxt", "@nestjs/common": "NestJS", "@nestjs/core": "NestJS",
    "express": "Express", "fastify": "Fastify", "koa": "Koa", "@koa/router": "Koa",
    "koa-router": "Koa", "firebase": "Firebase", "firebase-admin": "Firebase",
    "firebase-functions": "Firebase", "node:http": "Node.js HTTP", "http": "Node.js HTTP",
    "prisma": "Prisma", "@prisma/client": "Prisma", "tailwindcss": "Tailwind CSS",
    "better-sqlite3": "SQLite", "sqlite3": "SQLite", "node:sqlite": "SQLite", "pg": "PostgreSQL",
    "mysql2": "MySQL", "mysql": "MySQL", "mongodb": "MongoDB", "mongoose": "MongoDB",
    "redis": "Redis", "ioredis": "Redis",
}
_GO = {"net/http": "Go net/http", "github.com/gin-gonic/gin": "Gin",
       "github.com/gorilla/mux": "Gorilla Mux", "github.com/go-chi/chi": "Chi",
       "github.com/gofiber/fiber": "Fiber", "github.com/labstack/echo": "Echo"}
_PY = {"fastapi": "FastAPI", "flask": "Flask"}
_CONFIG = {"next": "Next.js", "vite": "Vite", "nuxt": "Nuxt", "tailwind": "Tailwind CSS"}
_PROVIDERS = {"sqlite": "SQLite", "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB",
              "cockroachdb": "CockroachDB", "sqlserver": "SQL Server"}
_QUOTED = r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`'''
_TRIVIA = re.compile(_QUOTED + r"|//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|<!--[\s\S]*?(?:-->|\Z)")
_IMPORT = re.compile(r'''\b(?:from\s*|(?:require|import)\s*(?:\(\s*)?)["']([^'"\s]+)["']''')
_LITERAL = r'''["'`]([^"'`\n$\\]*)["'`]'''


def _blank(match):
    return re.sub(r"[^\n]", " ", match[0])


class _Source:
    """Comments and literals are not instructions. Preserve their positions in the source."""
    def __init__(self, text):
        self.text = _TRIVIA.sub(lambda m: m[0] if m[0][0] in "'\"`" else _blank(m), text)
        self.code = re.sub(_QUOTED, _blank, self.text)
        self.newlines = None

    def matches(self, pattern, flags=0):
        # Patterns begin at the identifier or syntax token before the literal.
        for match in re.finditer(pattern, self.text, flags):
            if not self.code[match.start()].isspace():
                yield match

    def line(self, pos):
        if self.newlines is None:
            self.newlines = [m.start() for m in re.finditer("\n", self.text)]
        return 1 + bisect_left(self.newlines, pos)

    def packages(self):
        for hit in self.matches(_IMPORT):
            parts = hit[1].split("/")
            package = "/".join(parts[:2]) if parts[0].startswith("@") else parts[0]
            if package in _PACKAGES:
                yield _PACKAGES[package], self.line(hit.start()), "imports " + package


def _python(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return [], []
    imports, nodes = [], list(ast.walk(tree))
    for item in nodes:
        if isinstance(item, ast.Import):
            roots = [alias.name.split(".")[0] for alias in item.names]
        elif isinstance(item, ast.ImportFrom) and not item.level and item.module:
            roots = [item.module.split(".")[0]]
        else:
            continue
        imports.extend((_PY[name], item.lineno, "imports " + name) for name in roots if name in _PY)
    return imports, nodes


def _configs(name, text):
    def found(key):
        return 1 + text.count("\n", 0, max(0, text.find(key)))

    if name in {"package.json", "composer.json", "firebase.json", "angular.json"}:
        doc = json.loads(text)
        if not isinstance(doc, dict):
            return
        if name == "angular.json" and "projects" in doc:
            yield "Angular", found("projects"), "projects in angular.json"
        if name == "firebase.json" and {"functions", "firestore", "hosting", "database"} & doc.keys():
            yield "Firebase", 1, "Firebase configuration"
        if name not in {"package.json", "composer.json"}:
            return
        packages = _PACKAGES if name == "package.json" else {"laravel/framework": "Laravel"}
        groups = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
        for key in groups if name == "package.json" else ("require", "require-dev"):
            if isinstance(doc.get(key), dict):
                for pkg in doc[key].keys() & packages.keys():
                    hit = re.search('"' + re.escape(pkg) + r'"\s*:', text)
                    if hit:
                        yield packages[pkg], 1 + text.count("\n", 0, hit.start()), "dependency " + pkg
    elif match := re.fullmatch(r"(next|nuxt|vite|tailwind)\.config\.[mc]?[jt]s", name):
        signal = re.search(r"\b(?:export\s+default|module\.exports\s*=)", _Source(text).code)
        if signal:
            yield _CONFIG[match[1]], 1 + text.count("\n", 0, signal.start()), name
    elif name in {"Cargo.toml", "pyproject.toml"}:
        doc = tomllib.loads(text)
        if name == "Cargo.toml":
            if isinstance(doc.get("dependencies"), dict) and "axum" in doc["dependencies"]:
                yield "Axum", found("axum"), "dependency axum"
        else:
            def section(*keys):
                current = doc
                for key in keys:
                    current = current.get(key) if isinstance(current, dict) else None
                return current if isinstance(current, (dict, list)) else ()

            deps = section("project", "dependencies")
            poetry = section("tool", "poetry", "dependencies")
            for spec in [*deps, *poetry]:
                if isinstance(spec, str) and (hit := re.match(r"(?i)(fastapi|flask)(?=$|[<>=!~\s\[])", spec)):
                    yield _PY[hit[1].lower()], found(spec), "dependency " + hit[1]
    elif name.startswith("requirements") and name.endswith(".txt"):
        for i, row in enumerate(text.splitlines(), 1):
            if hit := re.match(r"(?i)\s*(fastapi|flask)(?=$|[<>=!~\s\[])", row):
                yield _PY[hit[1].lower()], i, "dependency " + hit[1]
    elif name == "pubspec.yaml":
        if hit := re.search(r"(?m)^[ \t]*flutter:\s*\n\s+(sdk:\s*flutter)\b", text):
            yield "Flutter", 1 + text.count("\n", 0, hit.start(1)), "SDK Flutter"
    elif name.endswith(".csproj") and "Microsoft.NET.Sdk.Web" in _Source(text).text:
        yield "ASP.NET Core", found("Microsoft.NET.Sdk.Web"), "SDK Web"
    elif name in {"pom.xml", "build.gradle", "build.gradle.kts"}:
        if "org.springframework.boot" in _Source(text).text:
            yield "Spring Boot", found("org.springframework.boot"), "dependency Spring Boot"
    elif name == "go.mod":
        for pkg, label in _GO.items():
            if re.search(r"(?m)^\s*(?:require\s+)?" + re.escape(pkg) + r"(?:/v\d+)?\s+v\d", text):
                yield label, found(pkg), "dependency " + pkg


def _signals(path, text):
    file = PurePosixPath(path)
    ext = file.suffix
    if ext == ".py":
        yield from _python(text)[0]
        return
    if ext not in _JS | _CPP | {".java", ".go", ".cs", ".rs", ".php", ".dart", ".prisma", ".vue", ".svelte"}:
        return
    source = _Source(text)
    code = source.code
    if ext in _JS | {".vue", ".svelte"}:
        yield from source.packages()
        if ext == ".vue" and re.search(r"(?:^|/)app/pages/.+\.vue$", path) and "<template" in source.text:
            yield "Nuxt", source.line(source.text.index("<template")), "Vue page convention in app/pages"
        if re.search(r"(?:^|/)app/(?:[^/]+/)*(?:page|layout)\.[jt]sx?$", path):
            if match := re.search(r"\bexport\s+default\b", code):
                yield "Next.js", source.line(match.start()), "App Router convention"
        if re.search(r"(?:^|/)app/(?:[^/]+/)*route\.[jt]s$", path):
            if match := next(_methods(code), None):
                yield "Next.js", source.line(match[1]), "App Router handler"
        if re.search(r"(?:^|/)routes/(?:[^/]+/)*\+(?:page|layout|error|server)\.(?:svelte|ts|js)$", path):
            yield "SvelteKit", 1, "file convention in routes"
    elif ext == ".prisma":
        if match := re.search(r"\b(?:datasource|model|generator)\s+\w+\s*\{", code):
            yield "Prisma", source.line(match.start()), "Prisma schema declaration"
            for hit in source.matches(r'\bprovider\s*=\s*"(\w+)"'):
                if hit[1] in _PROVIDERS:
                    yield _PROVIDERS[hit[1]], source.line(hit.start()), "Prisma provider"
    elif ext == ".dart":
        if hit := next(source.matches(r"""\bimport\s+['"]package:flutter/"""), None):
            yield "Flutter", source.line(hit.start()), "imports package:flutter"
    elif ext == ".cs":
        if hit := re.search(r"\b(?:Microsoft\.AspNetCore|WebApplication\.CreateBuilder)\b|\[ApiController\]", code):
            yield "ASP.NET Core", source.line(hit.start()), "API ASP.NET Core"
    elif ext == ".java":
        if hit := re.search(r"\bimport\s+org\.springframework\.boot\.|@SpringBootApplication\b", code):
            yield "Spring Boot", source.line(hit.start()), "API Spring Boot"
        elif hit := re.search(r"\bimport\s+org\.springframework\.web\.", code):
            yield "Spring Web", source.line(hit.start()), "API Spring Web"
    elif ext == ".php":
        if hit := re.search(r"\b(?:use\s+Illuminate\\|Route::(?:get|post|patch|put|delete)\s*\()", code):
            yield "Laravel", source.line(hit.start()), "API Laravel"
    elif ext == ".go":
        for block in source.matches(r'\bimport\s*(\([^)]*\)|(?:\w+\s+)?"[^"\n]+")'):
            for pkg, label in _GO.items():
                if re.search('"' + re.escape(pkg) + r'(?:/v\d+)?"', block[1]):
                    yield label, source.line(block.start(1) + block[1].find(pkg)), "imports " + pkg
    elif ext == ".rs":
        if hit := re.search(r"\baxum::", code):
            yield "Axum", source.line(hit.start()), "API axum"
    elif ext in _CPP:
        if hit := re.search(r"\b(?:class|struct)\s+\w*Bridge\b", code):
            yield "Bridge C++", source.line(hit.start()), "Bridge class or structure"
    if file.stem in {"sema_contract_bridge", "sema_consumer_bridge"} and (hit := re.search(r"\S", code)):
        yield "Bridge Sema", source.line(hit.start()), file.stem


def detect(files: dict[str, str]) -> list[dict]:
    """One piece of evidence per name, preferring explicit configuration over inference."""
    found = {}
    for path, text in sorted(files.items()):
        name = PurePosixPath(path).name
        try:
            config = list(_configs(name, text))
        except (ValueError, RecursionError):
            # An incomplete manifest during editing does not invalidate the others.
            config = []
        for priority, rows in enumerate((config, _signals(path, text))):
            for framework, line, reason in rows:
                evidence = (priority, path, line, reason)
                if framework not in found or evidence < found[framework]:
                    found[framework] = evidence
    return [dict(name=name, path=path, line=line, reason=reason)
            for name, (_, path, line, reason) in sorted(found.items())]


def _methods(code):
    for match in re.finditer(r"\bexport\s+(?:async\s+function|function|const|let|var)\s+(" + _HTTP + r")\b", code):
        yield match[1], match.start()
    for block in re.finditer(r"\bexport\s*\{([^}]*)\}", code):
        for name in re.finditer(r"(?:^|,)\s*(?:\w+\s+as\s+)?(" + _HTTP + r")\s*(?=,|$)", block[1]):
            yield name[1], block.start(1) + name.start(1)


def _url(*parts):
    """Normalize dynamic segments to the {id} format used in contracts."""
    url = "/" + "/".join(p.strip("/") for p in parts if p.strip("/"))
    url = re.sub(r"\[\[?(?:\.\.\.)?(\w+)\]\]?", r"{\1}", url)
    url = re.sub(r"(?<=/):(\w+)\b", r"{\1}", url)
    url = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", url)
    return re.sub(r"\{(\w+):[^}]+\}", r"{\1}", url)


def _file_routes(path, source):
    """Some directories have no URL. Layouts and private folders do not become pages."""
    suffix = r"(app|pages|routes)/(.+)\.(?:tsx?|jsx?|svelte|vue)$"
    match = re.search(r"(?:^|/)src/" + suffix, path) or re.search(r"(?:^|/)" + suffix, path)
    if not match or path.endswith(".d.ts"):
        return
    router, tail = match.groups()
    if router == "app" and tail.startswith("pages/") and path.endswith(".vue"):
        router, tail = "pages", tail[6:]
    *parents, name = tail.split("/")
    if router == "app" and any(p.startswith(("_", "(.)", "(..)")) for p in parents):
        return
    if router != "pages":
        parents = [p for p in parents if not p.startswith("@") and not re.fullmatch(r"\([^/]*\)", p)]
    default = re.search(r"\bexport\s+(?:default\b|\{[^}]*\bdefault\b\s*(?=[,}]))", source.code)
    if (router == "app" and name == "route") or (router == "routes" and name == "+server"):
        for method, pos in _methods(source.code):
            yield method, _url(*parents), source.line(pos)
    elif router == "app" and name == "page" and default:
        yield "VIEW", _url(*parents), source.line(default.start())
    elif router == "routes" and name == "+page" and path.endswith(".svelte"):
        yield "VIEW", _url(*parents), 1
    elif router == "pages" and name not in {"_app", "_document", "_error"}:
        if name != "index":
            parents.append(name)
        if path.endswith(".vue"):
            yield "VIEW", _url(*parents), 1
        elif default:
            method = "ANY" if parents[:1] == ["api"] else "VIEW"
            yield method, _url(*parents), source.line(default.start())


def _py_routes(text):
    imports, nodes = _python(text)
    if not imports:
        return
    prefixes = {}
    for node in nodes:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        creator = node.value.func
        name = creator.attr if isinstance(creator, ast.Attribute) else getattr(creator, "id", None)
        if name not in ("APIRouter", "FastAPI", "Blueprint", "Flask"):
            continue
        prefix = next((kw.value for kw in node.value.keywords if kw.arg in ("prefix", "url_prefix")), None)
        if prefix is not None and not (isinstance(prefix, ast.Constant) and isinstance(prefix.value, str)):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                prefixes[target.id] = prefix.value if prefix else ""
    for node in nodes:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute):
                continue
            receiver = getattr(deco.func.value, "id", None)
            if receiver not in prefixes:
                continue
            path = deco.args[0] if deco.args else next((kw.value for kw in deco.keywords if kw.arg == "path"), None)
            if not isinstance(path, ast.Constant) or not isinstance(path.value, str):
                continue
            methods = [deco.func.attr.upper()]
            if deco.func.attr in {"route", "api_route"}:
                values = next((kw.value for kw in deco.keywords if kw.arg == "methods"), None)
                methods = ["GET"] if values is None else [
                    v.value.upper() for v in getattr(values, "elts", ())
                    if isinstance(v, ast.Constant) and isinstance(v.value, str)]
            for method in methods:
                if re.fullmatch(_HTTP, method):
                    yield method, _url(prefixes[receiver], path.value), deco.lineno


def _js_routes(path, source):
    yield from _file_routes(path, source)
    packages = {pkg for pkg, _, _ in source.packages()}
    if packages & {"Express", "Fastify", "Koa"}:
        receivers = {"app", "fastify", "server", "router", "api"}
        receivers.update(m[1] for m in re.finditer(
            r"\b(?:const|var|let)\s+(\w+)\s*=\s*(?:new\s+)?(?:express(?:\.Router)?|fastify|Router|Fastify)\s*\(",
            source.code))
        for m in source.matches(r"\b(\w+)\.(" + _HTTP + r")\s*\(\s*" + _LITERAL + r"\s*,", re.I):
            if m[1] in receivers and m[3].startswith("/"):
                yield m[2].upper(), _url(m[3]), source.line(m.start())
    if "NestJS" in packages:
        prefix = ""
        for m in source.matches(r"@(Controller|" + _HTTP + r")\s*\(\s*(?:" + _LITERAL + r")?\s*\)", re.I):
            if m[1] == "Controller":
                prefix = m[2] or ""
            else:
                yield m[1].upper(), _url(prefix, m[2] or ""), source.line(m.start())
    if "React Router" in packages:
        for m in source.matches(r"<Route\b[^>]*?\bpath\s*=\s*" + _LITERAL):
            yield "VIEW", _url(m[1]), source.line(m.start())
    if packages & {"Angular", "React Router"}:
        for m in source.matches(r"\bpath\s*:\s*" + _LITERAL + r"\s*,\s*(?:component|loadComponent|loadChildren|element)\s*:"):
            yield "VIEW", _url(m[1]), source.line(m.start())
    if "Node.js HTTP" in packages:
        for m in source.matches(r"\b(\w+)\.url\s*===?\s*" + _LITERAL
                                + r"\s*&&\s*\1\.method\s*===?\s*['\"](" + _HTTP + r")['\"]"):
            yield m[3], _url(m[2]), source.line(m.start())


def _other_routes(ext, source):
    if ext == ".dart":
        for m in source.matches(r"\bGoRoute\s*\(\s*(?:name\s*:\s*['\"][^'\"]+['\"]\s*,\s*)?path\s*:\s*" + _LITERAL):
            yield "VIEW", _url(m[1]), source.line(m.start())
    elif ext == ".cs":
        for m in source.matches(r"\b\w+\.Map(" + _HTTP + r")\s*\(\s*" + _LITERAL + r"\s*,", re.I):
            yield m[1].upper(), _url(m[2]), source.line(m.start())
        prefix = ""
        for m in source.matches(r"\[(Route|Http(?:" + _HTTP + r"))(?:\(\s*" + _LITERAL + r"\s*\))?\]", re.I):
            if m[1] == "Route":
                prefix = m[2] or ""
            else:
                yield m[1][4:].upper(), _url(prefix, m[2] or ""), source.line(m.start())
    elif ext == ".java":
        prefix = ""
        for m in source.matches(r"@(Request|" + _HTTP + r")Mapping\b(?:\(\s*(?:(?:value|path)\s*=\s*)?"
                                + _LITERAL + r"[^)]*\))?(?!\()", re.I):
            if m[1] == "Request":
                prefix = m[2] or ""
            else:
                yield m[1].upper(), _url(prefix, m[2] or ""), source.line(m.start())
    elif ext == ".go":
        for m in source.matches(r"\b\w+\.(" + _HTTP + r"|HandleFunc)\s*\(\s*" + _LITERAL + r"\s*,"):
            url, verb = m[2], m[1]
            if verb == "HandleFunc":
                verb, url = url.split(" ", 1) if " " in url else ("ANY", url)
            if verb in {"ANY", *_HTTP.split("|")} and url.startswith("/"):
                yield verb, _url(url), source.line(m.start())
    elif ext == ".rs" and "axum::" in source.code:
        for m in source.matches(r"\.route\s*\(\s*" + _LITERAL + r"\s*,\s*(?:\w+::)*(" + _HTTP + r")\s*\(", re.I):
            yield m[2].upper(), _url(m[1]), source.line(m.start())
    elif ext == ".php":
        for m in source.matches(r"\bRoute::(" + _HTTP + r")\s*\(\s*" + _LITERAL + r"\s*,", re.I):
            yield m[1].upper(), _url(m[2]), source.line(m.start())


def routes(path: str, text: str) -> list[dict]:
    """Literal routes and convention-based pages. Does not resolve mounting across files."""
    ext = PurePosixPath(path).suffix
    if ext == ".py":
        rows = _py_routes(text)
    elif ext in _JS | {".svelte", ".vue"}:
        rows = _js_routes(path, _Source(text))
    elif ext in {".cs", ".java", ".go", ".php", ".rs", ".dart"}:
        rows = _other_routes(ext, _Source(text))
    else:
        return []
    return [dict(method=method, route=route, line=line)
            for method, route, line in sorted(set(rows), key=lambda r: (r[2], r[1], r[0]))
            if "#" not in route and not re.search(r"\?.*=", route)]
