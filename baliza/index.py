"""Fatos estáticos por arquivo. O índice é descartável e nunca aprova uma entrega."""
import ast
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import sqlite3
import stat
import sys

from . import __version__
from .import_forms import literal, name_of
from .rules import dotted, targets
from .performance import facts
from .similarity import features
from .symbols import decision, imports, scoped_nodes, sites

DATABASE = ".baliza/index.sqlite"
APPLICATION = 0x42414C5A
DECISIONS = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler,
             ast.comprehension, ast.match_case)


def token(value):
    # Localiza argumentos literais sem guardar a chamada ou seus valores.
    return sha256(value.encode("utf-8", "surrogatepass")).hexdigest()[:24]


def _calls(nodes):
    calls, arguments, conditions = [], [], []

    def add(node, name, shadowed=()):
        args = {}
        for pos, value in enumerate(node.args):
            if isinstance(value, ast.Starred):
                break
            args[str(pos)] = value
        args.update({kw.arg:kw.value for kw in node.keywords if kw.arg})
        values = {k:token(s) for k,a in args.items() if (s := literal(a))}
        calls.append([node.lineno, name, sorted(set(values.values()))])
        values.update({k:"$"+a.id for k,a in args.items()
                       if isinstance(a, ast.Name) and a.id not in shadowed})
        arguments.append(values)

    for node in nodes:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            test = node.test
            if (len(test.ops) == 1 and isinstance(test.ops[0], ast.In)
                    and isinstance(test.left, ast.Name)
                    and isinstance(test.comparators[0], (ast.List, ast.Tuple, ast.Set))):
                values = [literal(e) for e in test.comparators[0].elts]
                if values and all(values):
                    conditions.append([node.body[0].lineno, node.body[-1].end_lineno,
                                       test.left.id, sorted(token(s) for s in values)])
        if not isinstance(node, ast.Call) or not (name := name_of(node.func)):
            continue
        add(node, name)
        if name.rsplit(".", 1)[-1]=="map" and node.args and isinstance(node.args[0], ast.Lambda):
            fn = node.args[0]
            shadowed = {p.arg for p in [*fn.args.posonlyargs,*fn.args.args,*fn.args.kwonlyargs,
                                         fn.args.vararg,fn.args.kwarg] if p}
            if isinstance(fn.body, ast.Call) and (callee := name_of(fn.body.func)):
                if callee.split(".")[0] not in shadowed:
                    add(fn.body, callee, shadowed)
    return calls, arguments, conditions


def _operation(path, site, lines):
    nodes = list(scoped_nodes(site))
    complexity = 1 + sum(isinstance(n, DECISIONS) for n in nodes)
    complexity += sum(len(n.values) - 1 for n in nodes if isinstance(n, ast.BoolOp))
    op = dict(path=path, symbol=site.name, kind=site.kind, scope=site.scope,
              selector=site.selector, line=site.line, end=site.end,
              complexity=complexity, **features(nodes))
    op["parameters"] = list(site.parameters)
    op["call_sites"], op["arguments"], op["conditions"] = _calls(nodes)
    if not site.selector and site.name.startswith("test") and (note := decision(lines, site.line)):
        op["annotation"] = next(iter(note))  # O texto é lido apenas ao exibir o teste.
    return op


def fingerprints(record, tree):
    """O custo de comparar os corpos só se aplica ao recorte solicitado."""
    for op, site in zip(record["ops"], sites(tree)):
        body = ast.Module(body=site.body, type_ignores=[])
        op["fingerprint"] = token(ast.dump(body) + repr(site.parameters))


def analyze_source(path, text, *, trees=None, fingerprint=False):
    try:
        tree = ast.parse(text, filename=path)
        if trees is not None:
            trees[path] = tree
        lines = text.split("\n")
        names = {f"{base}.{sym}" if sym else base
                 for base, sym, _ in targets(tree, dotted(path), path.endswith("/__init__.py")) if base}
        ops = [_operation(path, site, lines) for site in sites(tree)]
        record = dict(imports=sorted(names), bindings=imports(tree, path), error=None,
                      ops=ops, cost=facts(tree, path, ops=ops))
        if fingerprint:
            fingerprints(record, tree)
        return record
    except (SyntaxError, ValueError, RecursionError) as exc:
        return dict(imports=[], bindings={}, ops=[], error=type(exc).__name__)


def _open(man):
    db = None
    try:
        path = man.path(DATABASE)
        for suffix in ("-wal", "-journal", "-shm"):
            if man.path(DATABASE + suffix).exists():
                return None
        if path.exists():
            if not path.is_file() or path.stat().st_nlink != 1:
                return None
            with path.open("rb") as fh:
                header = fh.read(100)
            if header[:16] != b"SQLite format 3\x00" or int.from_bytes(header[68:72], "big") != APPLICATION:
                return None
        else:
            path.parent.mkdir(exist_ok=True)
            path.touch(mode=0o600, exist_ok=False)
        db = sqlite3.connect(path, timeout=0.05)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA journal_mode=MEMORY")
        if db.execute("PRAGMA application_id").fetchone()[0] == 0:
            db.execute(f"PRAGMA application_id={APPLICATION}")
            db.execute("CREATE TABLE files(path TEXT PRIMARY KEY, digest TEXT, facts TEXT, checksum TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS brief(path TEXT PRIMARY KEY, data TEXT, checksum TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS links(
            path TEXT, line INTEGER, kind TEXT, target TEXT, PRIMARY KEY(path,line,kind,target)
        ) WITHOUT ROWID""")
        db.execute("CREATE INDEX IF NOT EXISTS incoming ON links(kind,target,path)")
        return db
    except (OSError, ValueError, sqlite3.Error):
        if db is not None:
            db.close()
        return None


def relations(path, record):
    """Persistir só as arestas diretas. A travessia indireta usa os símbolos atuais."""
    for name in record["imports"]:
        yield path, 0, "import", name
    for op in record["ops"]:
        line = op["line"]
        if op["kind"] != "action":
            yield path, line, "defines", f"{dotted(path)}.{op['scope']}"
        for _, name, args in op["call_sites"]:
            head, dot, tail = name.partition(".")
            if head in record["bindings"]:
                resolved = record["bindings"][head] + dot + tail
            elif head in ("self", "cls") and dot:
                resolved = f"{dotted(path)}.{op['scope'].rpartition('.')[0]}.{tail}"
            else:
                resolved = f"{dotted(path)}.{name}"
                if dot:
                    # Um import local pode usar o nome qualificado sem alias global.
                    yield path, line, "call", name
                    if record["is_test"]:
                        yield path, line, "test", name
            yield path, line, "call", resolved
            if record["is_test"]:
                yield path, line, "test", resolved
                for arg in args:
                    yield path, line, "literal", arg
        for table in op["tables"]:
            yield path, line, "table", table
        for write in op["writes"]:
            yield path, line, "write", write
        for guard in op["guards"]:
            yield path, line, "guard", guard["key"]
        if op.get("annotation"):
            yield path, line, "annotation", op["annotation"]


class _Deferred(dict):
    """O gancho reutiliza a inspeção sem desserializar operações alheias."""
    def __init__(self, brief, load):
        super().__init__(brief)
        self.load = load

    def expand(self):
        if self.load is not None:
            for key, value in self.load().items():
                self.setdefault(key, value)
            self.load = None
        return self

    def __missing__(self, key):
        if self.load is None:
            raise KeyError(key)
        return self.expand()[key]

    def get(self, key, default=None):
        if key not in self:
            self.expand()
        return super().get(key, default)


class Records(dict):
    def __init__(self, cache):
        super().__init__()
        self.cache = cache

    def linked(self, kind, targets):
        """Restrinja candidatos por índice. Fontes sujas sempre participam."""
        cache = self.cache
        if not cache or cache.db is None or not targets:
            return self.keys()
        try:
            related = set(cache.dirty)
            for target in targets:
                rows = cache.db.execute("SELECT path FROM links WHERE kind=? AND target=?",
                                        (kind, target))
                related.update(path for path, in rows)
            return related & self.keys()
        except sqlite3.Error:
            return self.keys()


class Cache:
    def __init__(self, man, db, defer):
        self.db = db
        self.version = f"{__version__}:{sys.implementation.cache_tag}:{man.sha256}:"
        self.records, self.texts, self.trees = {}, {}, {}
        self.saved, self.pending = {}, {}
        self.hits = self.misses = 0
        self.dirty = set()
        self.defer = defer
        self.inventory = None
        self.ignored = set()
        self.brief = {}
        self.counts = {}
        if db is not None:
            try:
                self.counts = dict(db.execute("SELECT path,count(*) FROM links GROUP BY path"))
                self.brief = {p:(s,h) for p,s,h in db.execute("SELECT path,data,checksum FROM brief")}
                column = "NULL" if defer else "facts"
                self.saved = {p: (d, f, c) for p, d, f, c in db.execute(
                    f"SELECT path, digest, {column}, checksum FROM files")}
            except sqlite3.Error:
                self.db = None

    def _detail(self, path, raw):
        digest, data, checksum = self.saved[path]
        try:
            if data is None:
                row = self.db.execute("SELECT facts FROM files WHERE path=? AND digest=?",
                                      (path, digest)).fetchone()
                data = row[0] if row else None
            if data and token(path + digest + data) == checksum:
                record = json.loads(data)
                if isinstance(record, dict) and isinstance(record.get("ops"), list):
                    return record
        except (sqlite3.Error, ValueError, TypeError, RecursionError):
            pass
        # Banco incompleto ou atualizado por outra sessão. Use o mesmo conteúdo já lido.
        self.hits -= 1
        return self._analyze(path, raw)

    def read(self, path, raw):
        digest = self.version + sha256(raw).hexdigest()
        self.pending[path] = digest
        saved = self.saved.get(path)
        if saved and saved[0] == digest:
            try:
                data, checksum = self.brief.get(path, ("", ""))
                if not data or token(path + digest + saved[2] + data) != checksum:
                    raise ValueError("sumário ausente")
                summary = json.loads(data)
                if summary.pop("relations", None) != self.counts.get(path, 0):
                    raise ValueError("índice de vínculos incompleto")
                self.hits += 1
                record = (_Deferred(summary, lambda: self._detail(path, raw))
                          if self.defer else self._detail(path, raw))
                self.records[path] = record
                return record
            except (ValueError, TypeError, RecursionError):
                pass
        return self._analyze(path, raw)

    def _analyze(self, path, raw):
        self.misses += 1
        self.dirty.add(path)
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        self.texts[path] = text
        record = analyze_source(path, text, trees=self.trees)
        self.records.setdefault(path, record)
        return record

    def save(self):
        if self.db is None:
            return
        updates, briefs, edges = [], [], []
        for path in sorted(self.dirty & self.records.keys()):
            record = self.records[path]
            if isinstance(record, _Deferred):
                record.expand()
            data = json.dumps(record, separators=(",", ":"))
            digest = self.pending[path]
            row = digest, data, token(path + digest + data)
            updates.append((path, *row))
            short = {k:record.get(k) for k in ("module","is_test","error","bindings","imports","inspection")}
            direct = set(relations(path, record))
            short["relations"] = len(direct)
            edges.extend(sorted(direct))
            summary = json.dumps(short, separators=(",", ":"))
            briefs.append((path, summary, token(path + digest + row[2] + summary)))
        removed = self.saved.keys() - self.records.keys()
        if not updates and not removed:
            return
        try:
            with self.db:
                self.db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in removed])
                self.db.executemany("DELETE FROM brief WHERE path=?", [(p,) for p in removed])
                self.db.executemany("DELETE FROM links WHERE path=?",
                                    [(p,) for p in removed | self.dirty])
                self.db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", updates)
                self.db.executemany("INSERT OR REPLACE INTO brief VALUES (?,?,?)", briefs)
                self.db.executemany("INSERT INTO links VALUES (?,?,?,?)", edges)
        except sqlite3.Error:
            pass  # Uma segunda execução pode estar atualizando o índice.


@contextmanager
def local_cache(man, *, persist=True, defer=False):
    db = _open(man) if persist else None
    try:
        cache = Cache(man, db, defer)
        yield cache
        cache.save()
    finally:
        if db is not None:
            db.close()


def _sources(root):
    """A raiz já passou por confined. Desça apenas por diretórios reais."""
    if not root.is_dir():
        if root.suffix == ".py":
            yield root, True
        return
    pending = [root]
    while pending:
        parent = pending.pop()
        with os.scandir(parent) as items:
            for item in items:
                if item.name == "__pycache__":
                    continue
                path = parent / item.name
                meta = item.stat(follow_symlinks=False)
                if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_reparse_tag", 0):
                    if path.suffix == ".py":
                        yield path, False
                elif stat.S_ISDIR(meta.st_mode):
                    pending.append(path)
                elif path.suffix == ".py":
                    yield path, stat.S_ISREG(meta.st_mode)


def collect(man, *, persist=False, stats=None, cache=None):
    """Atualize somente fontes alteradas, mesmo com data e tamanho preservados."""
    if cache is None:
        with local_cache(man, persist=persist) as local:
            result = collect(man, stats=stats, cache=local)
            result.cache = None
            return result
    tests = {t for mod in man.modules.values() for t in mod.tests}
    paths = {}
    for root in sorted(tests | {m.root for m in man.modules.values()}):
        for source, regular in _sources(man.path(root)):
            paths[source.relative_to(man.workspace).as_posix()] = (source, regular)
    # Filter before reading source bytes and before persisting facts or links.
    from .ignore import ignore_paths
    ignored = ignore_paths(man.workspace, paths)
    cache.ignored = ignored
    paths = {path: item for path, item in paths.items() if path not in ignored}
    cache.inventory = {p for p in paths if man.match(p)}
    result = Records(cache)
    for path in sorted(paths.keys() - man.exclude.keys()):
        try:
            source, regular = paths[path]
            if not regular:
                raise ValueError("fonte indisponível")
            record = cache.read(path, source.read_bytes())
        except (OSError, ValueError) as exc:
            record = dict(imports=[], bindings={}, ops=[], error=type(exc).__name__)
        mod = man.match(path)
        record.update(module=mod.name if mod else None,
                      is_test=any(path == t or path.startswith(t + "/") for t in tests))
        result[path] = record
    if stats is not None:
        stats.update(hits=cache.hits, misses=cache.misses, persistent=cache.db is not None)
    return result
