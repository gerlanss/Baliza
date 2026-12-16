"""Multilingual navigation index. Never imports project modules."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import PurePosixPath
import posixpath
import re
import sqlite3
import stat

from . import __version__
from .languages import LANGUAGES, analyze
from .manifest import Manifest, confined
from .index import _open, _purge_db, token
from .ignore import ignore_paths

_IGNORED = frozenset("""
    .git .hg .svn .agents .codex .claude .baliza .sentryward .tmp .venv venv
    node_modules bower_components __pycache__ .next .nuxt .output .angular .dart_tool
    .svelte-kit .gradle .cache .idea .vs .pytest_cache .mypy_cache .turbo
    dist coverage target vendor generated build obj out
""".split())
_CONFIG = frozenset("""
    package.json package-lock.json yarn.lock pnpm-lock.yaml tsconfig.json jsconfig.json
    angular.json firebase.json pubspec.yaml pubspec.lock pyproject.toml composer.json
    composer.lock pom.xml build.gradle build.gradle.kts go.mod go.sum Cargo.toml Cargo.lock
    CMakeLists.txt sema.config.json
    architecture.json pytest.ini .pytest.ini setup.cfg tox.ini phpunit.xml phpunit.xml.dist
    jest.config.json vitest.config.json global.json Directory.Build.targets Directory.Build.props
    settings.gradle settings.gradle.kts gradle.properties gradlew gradlew.bat mvnw mvnw.cmd
    go.work go.work.sum pnpm-workspace.yaml uv.lock poetry.lock Pipfile Pipfile.lock bun.lock
""".split())
_WEB = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".svelte", ".vue")
_IMPORT = re.compile(
    r"""\b(?:import|export)\s+(?:([\w{},$*\s]+?)\s+from\s+)?['"]([^'"\r\n]+)['"]""")
_REQUIRE = re.compile(
    r"""\b(?:(?:const|let|var)\s+([\w{},:$ ]+)|module\.exports)\s*=\s*require\(\s*['"]([^'"\r\n]+)['"]""")
_TEST = re.compile(r"(?:^|/)(?:__tests__|tests?|spec)/|(?:^|/)test_[^/]+$|[._-](?:test|spec)\.\w+$", re.I)
MAX_FILES, MAX_BYTES = 30000, 128*1024*1024


def _input(name):
    ext = PurePosixPath(name).suffix.lower()
    return (ext in LANGUAGES or ext in {".csproj", ".sema"}
            or name in _CONFIG or name.startswith("requirements") and ext == ".txt")


def inventory(root):
    """Exclude tool directories, links, and ignored paths."""
    pending = [root]
    found = []
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as children:
            for item in sorted(children, key=lambda x: x.name):
                name = item.name
                if name in _IGNORED or name.startswith(".env") or name.endswith((".min.js", ".min.css")):
                    continue
                info = item.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0):
                    continue
                file = directory / name
                if stat.S_ISDIR(info.st_mode):
                    pending.append(file)
                elif stat.S_ISREG(info.st_mode) and _input(name):
                    found.append((file.relative_to(root).as_posix(), info.st_size))
    ignored = ignore_paths(root, (path for path, _ in found))
    yield from ((path, size) for path, size in found if path not in ignored)


def validate_root(root):
    if not any(PurePosixPath(path).suffix.lower() in LANGUAGES for path, _ in inventory(root)):
        raise ValueError("no recognized language files in the project")


def read(root):
    files, skipped = {}, []
    total = 0
    for path, size in inventory(root):
        if size > 2*1024*1024 or total + size > MAX_BYTES or len(files) >= MAX_FILES:
            skipped.append(path)
            continue
        try:
            data = (root / path).read_bytes()
            if b"\x00" in data:
                raise ValueError("binary file")
            files[path] = data.decode("utf-8-sig")
            total += len(data)
        except (OSError, ValueError):
            skipped.append(path)
    return files, skipped


def _aliases(files):
    paths = {}
    for cfg in ("tsconfig.json", "jsconfig.json"):
        if cfg in files:
            try:
                opts = json.loads(files[cfg]).get("compilerOptions", {})
                for source, replacements in opts.get("paths", {}).items():
                    if source.endswith("*") and isinstance(replacements, list):
                        paths[source[:-1]] = [posixpath.join(opts.get("baseUrl", "."), v[:-1])
                                              for v in replacements if isinstance(v,str) and v.endswith("*")]
            except (AttributeError, ValueError, TypeError, RecursionError):
                pass
    return paths


def _resolve(files, aliases, path, source):
    if source.startswith(("./", "../")):
        bases = [posixpath.join(posixpath.dirname(path), source)]
    else:
        prefix = max((k for k in aliases if source.startswith(k)), key=len, default=None)
        if prefix is None:
            return None, False
        bases = [s + source[len(prefix):] for s in aliases[prefix]]
    for base in bases:
        name = posixpath.normpath(base)
        if name in files:
            return name, True
        if name.endswith((".js", ".jsx", ".mjs", ".cjs")):
            name = posixpath.splitext(name)[0]
        for stem in (name, name + "/index"):
            for ext in _WEB:
                if stem + ext in files:
                    return stem + ext, True
    return None, True


def imports(text):
    from .frameworks import _Source
    source_file = _Source(text)
    for pattern in (_IMPORT, _REQUIRE):
        for match in source_file.matches(pattern):
            symbols, source = match.groups()
            names = {}
            if symbols:
                head, _, group = symbols.partition("{")
                if head.strip() and not head.lstrip().startswith("*"):
                    names[head.strip().rstrip(",")] = "default"
                for pair in group.rstrip("} \t\r\n").split(","):
                    parts = re.split(r"\s+as\s+|\s*:\s*", pair.strip().removeprefix("type "))
                    if parts[0]:
                        names[parts[-1]] = parts[0]
            yield dict(source=source, line=source_file.line(match.start()), names=names)


def _facts(path, text):
    from .frameworks import routes, _Source
    from . import organization, responsibilities, flow, scenarios, structure, stock
    data = analyze(path, text)
    data["organization"] = organization.facts(path, text)
    data["responsibilities"] = responsibilities.facts(path, text)
    data["flow"] = flow.facts(path, text)
    data["scenarios"] = scenarios.facts(path, text)
    if path.endswith(".py"):
        data["stock"] = stock.facts(path, text)
    data["structure"] = structure.facts(path, text, data)
    data["routes"] = routes(path, text)
    data["imports"] = list(imports(text)) if path.endswith(_WEB) else []
    # Simple re-export of an imported function, including after extraction.
    if data["imports"]:
        data["forwards"] = re.findall(r"(?m)^[ \t]*export\s*\{\s*([\w$]+)\s*\}[ \t]*;?[ \t]*\r?$",
                                      _Source(text).code)
    return data


def _records(man, files, persist, *, historical=False):
    """The cache stores local facts. Links resolve against the current tree."""
    if ignore_paths(man.workspace, files):
        raise ValueError("exclusion rules changed during indexing")
    db = _open(man) if persist else None
    if db is not None:
        try:
            _purge_db(man, db)
        except (OSError, ValueError, sqlite3.Error):
            db.close()
            db = None
    records, changed, previous = {}, [], {}
    table = "base_sources" if historical else "sources"
    try:
        if db:
            try:
                db.execute(f"CREATE TABLE IF NOT EXISTS {table}(path TEXT PRIMARY KEY,digest TEXT,facts TEXT,checksum TEXT)")
                previous = dict(db.execute(f"SELECT path,digest FROM {table}"))
            except sqlite3.Error:
                db.close()
                db = None
        for path, text in files.items():
            if PurePosixPath(path).suffix.lower() not in LANGUAGES:
                continue
            digest = token(__version__ + "\0" + text)
            if db and previous.get(path) == digest:
                try:
                    data, checksum = db.execute(f"SELECT facts,checksum FROM {table} WHERE path=? AND digest=?",
                                                (path, digest)).fetchone()
                    if token(path + digest + data) == checksum:
                        records[path] = json.loads(data)
                        continue
                except (TypeError, ValueError, RecursionError, sqlite3.Error):
                    pass
            records[path] = _facts(path, text)
            if db:
                data = json.dumps(records[path], separators=(",", ":"))
                changed.append((path, digest, data, token(path + digest + data)))
        if db:
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if ignore_paths(man.workspace, files):
                        raise ValueError("exclusion rules changed during indexing")
                    if not historical or len(previous) > 512:
                        db.executemany(f"DELETE FROM {table} WHERE path=?", [(p,) for p in previous.keys()-records.keys()])
                    db.executemany(f"INSERT OR REPLACE INTO {table} VALUES (?,?,?,?)", changed)
                    if ignore_paths(man.workspace, files):
                        raise ValueError("exclusion rules changed during indexing")
            except sqlite3.Error:
                pass
    finally:
        if db:
            db.close()
    return records


def _contracts(files):
    """Implementation references, without interpreting or approving the contract."""
    from .frameworks import _Source
    labels = {"python": "Python", "typescript": "TypeScript", "javascript": "JavaScript", "dart": "Dart"}
    for path, text in files.items():
        if not path.endswith(".sema"):
            continue
        module = task = None
        for number, line in enumerate(_Source(text).code.splitlines(), 1):
            if match := re.match(r"\s*module\s+([\w.]+)", line):
                module, task = match[1], None
            elif match := re.match(r"\s*task\s+(\w+)", line):
                task = match[1]
            elif module and task and (match := re.match(r"\s*(simbolo|typescript|python|javascript|dart|ts_\w+):\s*([\w.$]+)", line)):
                language = "TypeScript" if match[1].startswith("ts_") else labels.get(match[1])
                yield match[2].split(".")[-1], language, dict(path=path, line=number, name=module+"."+task)


def _enclosing(symbols, line):
    found = [s for s in symbols if s["line"] <= line <= s["end"]]
    return min(found, key=lambda s:s["end"]-s["line"], default=None)


class Project:
    def __init__(self, root, *, persist=True, snapshot=None, reuse=None, historical=False, allow_empty=False):
        self.root = root.resolve()
        if snapshot is None:
            self.files, self.skipped = read(self.root)
        else:
            # Simulate integration results without publishing data to the project cache.
            self.files, self.skipped = snapshot
            persist = False
        identity = sha256(("portable:"+__version__).encode()).hexdigest()
        self.man = Manifest(self.root, {}, {}, {}, identity)
        self.persistent = persist
        if reuse is None:
            self.records = _records(self.man, self.files, persist)
        else:
            # Unchanged files share immutable facts. Reconnect the graph for this snapshot only.
            changed = {p: text for p, text in self.files.items() if reuse.files.get(p) != text}
            extra = _records(self.man, changed, historical and reuse.persistent, historical=historical)
            self.records = {p: extra[p] if p in extra else reuse.records[p] for p in self.files
                            if PurePosixPath(p).suffix.lower() in LANGUAGES}
        if not self.records and (not allow_empty or self.skipped):
            raise ValueError("no analyzable source files. Check extensions, size limits, and UTF-8.")
        self.aliases = _aliases(self.files)
        self.symbols = defaultdict(list)
        self.by_file = defaultdict(list)
        self.outgoing = defaultdict(list)
        self.incoming = defaultdict(list)
        self.missing = []
        self.contracts = defaultdict(dict)
        self.contract_refs = []
        self.forwards = {}
        for p, record in self.records.items():
            for symbol in record["symbols"]:
                self.symbols[symbol["name"]].append((p, symbol))
            for name in record.get("forwards", ()):
                choices = [i for i in record["imports"] if name in i["names"]]
                if len(choices) == 1:
                    row = choices[0]
                    dest, _ = _resolve(self.files, self.aliases, p, row["source"])
                    if dest in self.records:
                        self.forwards[p, name] = dest, row["names"][name]
        for name, language, location in _contracts(self.files):
            matches = [(p, fn) for p, fn in self.symbols.get(name, ()) if not language or self.language(p) == language]
            if len(matches) == 1:
                p, fn = matches[0]
                self.contract_refs.append((p, fn["line"], location, language))
                # A namesake in another language can have its own binding.
                self.contracts[p, name].setdefault(location["name"], location)
        for path, data in self.records.items():
            self._connect(path, data)

    def _connect(self, path, data):
        aliases = {}
        for row in data["imports"]:
            dest, local = _resolve(self.files, self.aliases, path, row["source"])
            if dest in self.records:
                self.by_file[path].append(dict(path=dest, line=row["line"], name=row["source"]))
            elif local and not dest and not PurePosixPath(row["source"]).suffix:
                self.missing.append(dict(path=path, line=row["line"], name=row["source"]))
            for name, target in row["names"].items():
                aliases[name] = dest, target
        for call in data["calls"]:
            name = call["name"]
            if name in aliases:
                dest, original = aliases[name]
                if not dest:
                    continue
                dest, original = self.forwards.get((dest, original), (dest, original))
                candidates = [(p,s) for p,s in self.symbols[name if original=="default" else original] if p==dest]
            else:
                candidates = [(p,s) for p,s in self.symbols[name] if p==path]
                if not candidates and not path.endswith(_WEB) and len(self.symbols[name])==1:
                    p, symbol = self.symbols[name][0]
                    if self.language(p)==self.language(path):
                        candidates = [(p, symbol)]
            if len(candidates)!=1:
                continue
            dest, target = candidates[0]
            owner = _enclosing(data["symbols"], call["line"])
            caller = owner["name"] if owner else "<arquivo>"
            self.outgoing[path].append(dict(path=dest, name=target["name"], line=target["line"],
                                             call_line=call["line"], caller=caller))
            self.incoming[dest].append(dict(path=path, line=call["line"], name=caller,
                                            target=target["name"], target_line=target["line"]))

    @staticmethod
    def language(path):
        return LANGUAGES[PurePosixPath(path).suffix.lower()]

    def overview(self):
        from .frameworks import detect
        paths = sorted(self.records)
        languages = Counter(self.language(p) for p in paths)
        routes = [dict(row, path=p) for p in paths for row in self.records[p]["routes"]]
        return dict(languages=dict(sorted(languages.items())), frameworks=detect(self.files),
                    files=len(paths), symbols=sum(len(self.records[p]["symbols"]) for p in paths),
                    routes=routes, skipped=self.skipped,
                    contracts=sum(len(r) for r in self.contracts.values()))

    def query(self, path, symbol=None, line=None, *, relation_limit=5):
        from .relations import related
        confined(self.root, path)
        if path not in self.records:
            raise ValueError(f"source is not indexed: {path}")
        record = self.records[path]
        target = None
        if symbol is not None:
            found = [s for s in record["symbols"] if s["name"]==symbol]
            if len(found)!=1:
                raise ValueError("ambiguous symbol, specify --line" if found else "symbol not found")
            target = found[0]
        elif line is not None:
            if not 1<=line<=len(self.files[path].splitlines()):
                raise ValueError("line is outside the file")
            target = _enclosing(record["symbols"], line)
            if not target:
                raise ValueError("no symbol recognized on this line")
        uses = [r for r in self.incoming[path] if not target or
                (r["target"],r["target_line"])==(target["name"],target["line"])]
        deps = [r for r in self.outgoing[path] if not target or target["line"]<=r["call_line"]<=target["end"]]
        refs = {}
        for name in ([target["name"]] if target else [s["name"] for s in record["symbols"]]):
            refs.update(self.contracts.get((path, name), {}))
        for row in uses:
            refs.update(self.contracts.get((row["path"], row["name"]), {}))
        result = dict(path=path, language=self.language(path), target=target,
                      dependencies=deps, consumers=[r for r in uses if not _TEST.search(r["path"])],
                      tests=[r for r in uses if _TEST.search(r["path"])], contracts=list(refs.values()),
                      routes=record["routes"], skipped=self.skipped)
        if not target:
            result.update(symbols=record["symbols"], imports=self.by_file.get(path, []))
        links = list(related(self, path, target))
        if links:
            result["relations"] = links[:relation_limit]
        return result
