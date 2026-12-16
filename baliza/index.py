"""Static facts by file. The disposable index never approves a delivery."""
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
    # Locate literal arguments without storing the call or its values.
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
        op["annotation"] = next(iter(note))  # Read the text only when displaying the test.
    return op


def fingerprints(record, tree):
    """Body comparison costs apply only to the requested selection."""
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
        existing = path.exists()
        if existing:
            if not path.is_file() or path.stat().st_nlink != 1:
                return None
            identity = path.stat()
            with path.open("rb") as fh:
                header = fh.read(100)
            if (header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01"
                    or int.from_bytes(header[68:72], "big") != APPLICATION):
                return None
            readonly = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.05)
            try:
                readonly.execute("PRAGMA trusted_schema=OFF")
                _check_purge_schema(readonly)
            finally:
                readonly.close()
        else:
            path.parent.mkdir(exist_ok=True)
            path.touch(mode=0o600, exist_ok=False)
            identity = path.stat()
        current = man.path(DATABASE).stat()
        if current.st_nlink != 1 or (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
            return None
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.05)
        db.execute("PRAGMA trusted_schema=OFF")
        current = man.path(DATABASE).stat()
        if current.st_nlink != 1 or (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
            db.close()
            return None
        if existing:
            if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION:
                db.close()
                return None
            _check_purge_schema(db)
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


_PURGE_TABLES = ("sources", "base_sources", "files", "brief", "links")
_PURGE_COLUMNS = {
    "sources": ("path", "digest", "facts", "checksum"),
    "base_sources": ("path", "digest", "facts", "checksum"),
    "files": ("path", "digest", "facts", "checksum"),
    "brief": ("path", "data", "checksum"),
    "links": ("path", "line", "kind", "target"),
}
_MEMORY_COLUMNS = ("query", "expires", "hashes")


def _check_purge_schema(db):
    allowed_tables = {*_PURGE_TABLES, "seen_context"}
    for name, kind, owner in db.execute(
            "SELECT name,type,tbl_name FROM sqlite_master WHERE name NOT LIKE 'sqlite_autoindex_%'"):
        if kind == "table" and name in allowed_tables:
            continue
        if kind == "index" and name == "incoming" and owner == "links":
            continue
        raise ValueError("unexpected managed index schema")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='seen_context' AND type='table'").fetchone():
        if tuple(row[1] for row in db.execute("PRAGMA table_info(seen_context)")) != _MEMORY_COLUMNS:
            raise ValueError("invalid managed index schema")
    tables = {name: kind for name, kind in db.execute(
        "SELECT name,type FROM sqlite_master WHERE name IN "
        "('sources','base_sources','files','brief','links')")}
    if any(tables.get(name) != "table" for name in ("files", "brief", "links")):
        raise ValueError("invalid managed index schema")
    for name, kind in tables.items():
        if kind != "table":
            raise ValueError("invalid managed index")
        sql = db.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()[0]
        if not isinstance(sql, str) or sql.lstrip().upper().startswith("CREATE VIRTUAL"):
            raise ValueError("invalid managed index")
        if tuple(row[1] for row in db.execute(f"PRAGMA table_info({name})")) != _PURGE_COLUMNS[name]:
            raise ValueError("invalid managed index schema")
    return tables


def _purge_db(man, db, *, guard=None):
    """Remove ignored paths transactionally from every managed path index."""
    from pathlib import PurePosixPath
    from .ignore import ignore_paths

    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    try:
        if guard is not None and not guard():
            raise ValueError("managed index changed during cleanup")
        tables = _check_purge_schema(db)
        candidates = set()
        for name in _PURGE_TABLES:
            if name not in tables:
                continue
            for row, in db.execute(f"SELECT DISTINCT path FROM {name}"):
                if (not isinstance(row, str) or not row or "\\" in row
                        or len(row) > 4096
                        or "\x00" in row or row.startswith("/")
                        or str(PurePosixPath(row)) != row
                        or any(part in ("", ".", "..") for part in row.split("/"))
                        or (len(row) > 1 and row[1] == ":")):
                    raise ValueError("invalid managed index path")
                candidates.add(row)
                if len(candidates) > 100000:
                    raise ValueError("managed index exceeds cleanup limits")
        ignored = ignore_paths(man.workspace, candidates)
        if guard is not None and not guard():
            raise ValueError("managed index changed during cleanup")
        for name in _PURGE_TABLES:
            if name in tables:
                db.executemany(f"DELETE FROM {name} WHERE path=?", ((p,) for p in ignored))
        if ignored and ignore_paths(man.workspace, candidates) != ignored:
            raise ValueError("exclusion rules changed during index cleanup")
        if guard is not None and not guard():
            raise ValueError("managed index changed during cleanup")
        db.commit()
        return len(ignored)
    except Exception:
        db.rollback()
        raise


def purge_ignored(man):
    """Report whether an existing, managed cache was purged; never create one."""
    db = None
    try:
        path = man.path(DATABASE)
        if not path.exists():
            return "absent"
        if (not path.is_file() or path.stat().st_nlink != 1 or
                any(man.path(DATABASE + suffix).exists() for suffix in ("-wal", "-journal", "-shm"))):
            return "unavailable"
        original = path.stat()
        def unchanged():
            try:
                current = man.path(DATABASE).stat()
                return (current.st_nlink == 1 and
                        (current.st_dev, current.st_ino) == (original.st_dev, original.st_ino) and
                        not any(man.path(DATABASE + suffix).exists() for suffix in ("-wal", "-journal", "-shm")))
            except (OSError, ValueError):
                return False
        with path.open("rb") as handle:
            header = handle.read(100)
        if (header[:16] != b"SQLite format 3\x00" or header[18:20] != b"\x01\x01"
                or int.from_bytes(header[68:72], "big") != APPLICATION):
            return "unavailable"
        readonly = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.05)
        try:
            readonly.execute("PRAGMA trusted_schema=OFF")
            _check_purge_schema(readonly)
        finally:
            readonly.close()
        if not unchanged():
            return "unavailable"
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.05)
        db.execute("PRAGMA trusted_schema=OFF")
        if not unchanged():
            return "unavailable"
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION:
            return "unavailable"
        _check_purge_schema(db)
        db.execute("PRAGMA journal_mode=MEMORY")
        _purge_db(man, db, guard=unchanged)
        return "clean"
    except (OSError, ValueError, sqlite3.Error):
        return "unavailable"
    finally:
        if db is not None:
            db.close()


def relations(path, record):
    """Persist direct edges only. Indirect traversal uses current symbols."""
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
                    # A local import can use its qualified name without a global alias.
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
    """The hook reuses inspection without deserializing unrelated operations."""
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
        """Restrict candidates using the index. Changed sources are always included."""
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
        self.root = man.workspace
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
        # An incomplete database or another session changed it. Reuse the content already read.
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
                    raise ValueError("missing summary")
                summary = json.loads(data)
                if summary.pop("relations", None) != self.counts.get(path, 0):
                    raise ValueError("incomplete link index")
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
                self.db.execute("BEGIN IMMEDIATE")
                from .ignore import ignore_paths
                candidates = set(self.records)
                ignored = ignore_paths(self.root, candidates)
                if ignored:
                    raise ValueError("exclusion rules changed during indexing")
                self.db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in removed])
                self.db.executemany("DELETE FROM brief WHERE path=?", [(p,) for p in removed])
                self.db.executemany("DELETE FROM links WHERE path=?",
                                    [(p,) for p in removed | self.dirty])
                self.db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", updates)
                self.db.executemany("INSERT OR REPLACE INTO brief VALUES (?,?,?)", briefs)
                self.db.executemany("INSERT INTO links VALUES (?,?,?,?)", edges)
                if ignore_paths(self.root, candidates) != ignored:
                    raise ValueError("exclusion rules changed during indexing")
        except sqlite3.Error:
            pass  # Another execution may be updating the index.


@contextmanager
def local_cache(man, *, persist=True, defer=False):
    db = _open(man) if persist else None
    if db is not None:
        try:
            _purge_db(man, db)
        except (OSError, ValueError, sqlite3.Error):
            db.close()
            db = None
    try:
        cache = Cache(man, db, defer)
        yield cache
        cache.save()
    finally:
        if db is not None:
            db.close()


def _sources(root):
    """The root already passed confined. Traverse only real directories."""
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
    """Update only changed sources, even when timestamp and size are unchanged."""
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
                raise ValueError("source unavailable")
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
