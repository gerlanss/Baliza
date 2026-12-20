"""Manifest reading, workspace confinement, and generated module maps."""
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath
import json
from hashlib import sha256
import re
import stat

VALID_ID = re.compile(r"^[a-z][a-z0-9_]*$")
START, END = "# arquitetura:mapa-inicio", "# arquitetura:mapa-fim"
EXCEPTIONS = {"generated", "vendor", "migration", "fixture"}

@dataclass
class Module:
    name: str
    root: str
    entry: str
    public: frozenset[str]
    calls: tuple[str, ...]
    tests: tuple[str, ...]
    responsibility: str
    caveat: str

@dataclass
class Manifest:
    workspace: Path
    modules: dict[str, Module]
    exclude: dict[str, dict]
    urgent: dict[str, dict]
    sha256: str
    libraries: dict = field(default_factory=dict)  # lib -> {"allowed": frozenset, "reason": str}
    unmapped: str = "error"  # error | warn
    test_directory: str | None = None

    def path(self, item: str) -> Path:
        return confined(self.workspace, item)

    def match(self, p: str) -> Module | None:
        return next((m for m in self.modules.values() if p.startswith(m.root + "/")), None)

    def header(self, mod: Module, *, language="en") -> str:
        incoming = sorted(m.name for m in self.modules.values() if mod.name in m.calls)
        def fmt(s): return ", ".join(s) if s else "—"
        labels = (("Módulo", "Responsabilidade", "Entrada", "Chamado por", "Pode chamar", "Testes", "Atenção")
                  if language == "pt" else
                  ("Module", "Responsibility", "Entry point", "Called by", "May call", "Tests", "Caution"))
        values = (mod.name, mod.responsibility, mod.entry, fmt(incoming), fmt(mod.calls),
                  fmt(mod.tests), mod.caveat or "—")
        return "\n".join([START, *(f"# {label}: {value}" for label, value in zip(labels, values)), END])

    def header_matches(self, source: str, mod: Module) -> bool:
        """Both generated formats are valid; any content mismatch is still stale."""
        return any(with_header(source, self.header(mod, language=language)) == source
                   for language in ("en", "pt"))

def confined(root: Path, item: str) -> Path:
    if not isinstance(item, str) or not item or "\\" in item or item.startswith("/") or re.match(r"^[a-zA-Z]:", item):
        raise ValueError(f"invalid path: {item!r}")
    pos = PurePosixPath(item)
    if str(pos) != item or any(x in (".", "..") for x in item.split("/")):
        raise ValueError(f"non-canonical path: {item!r}")
    p = root
    for part in pos.parts:
        p /= part
        try:
            metadata = p.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1):
            raise ValueError(f"filesystem link outside the pilot scope: {item}")
    if not p.resolve().is_relative_to(root):
        raise ValueError(f"path outside the workspace: {item}")
    return p

def line(s) -> str:
    if not isinstance(s,str) or not s.strip() or any(c in s for c in "\r\n\x00"):
        raise ValueError("description must fit on one line")
    return s.strip()

def load(workspace: Path) -> Manifest:
    root = workspace.resolve()
    manifest_bytes = confined(root, "architecture.json").read_bytes()
    data = json.loads(manifest_bytes.decode("utf-8"))
    if not isinstance(data,dict) or data.get("schema") != 1 or not isinstance(data.get("modules"),list):
        raise ValueError("expected architecture.json manifest, version 1")
    modules = {}
    for row in data["modules"]:
        name, base, entry = row["name"], row["root"], row["entry"]
        if not VALID_ID.fullmatch(name) or name in modules:
            raise ValueError(f"invalid or duplicate module: {name}")
        if any(base == m.root or base.startswith(m.root+"/") or m.root.startswith(base+"/") for m in modules.values()):
            raise ValueError(f"overlapping boundaries: {base}")
        if not confined(root,base).is_dir() or not confined(root,entry).is_file() or not entry.startswith(base+"/") or PurePosixPath(entry).name != "__init__.py":
            raise ValueError(f"entry {entry} must be an __init__.py inside the module")
        tests = tuple(row["tests"])
        if not tests or not all(confined(root,p).exists() for p in tests):
            raise ValueError(f"missing test path in {name}")
        public = frozenset(row["public"])
        if not public or not all(VALID_ID.fullmatch(s) for s in public):
            raise ValueError(f"invalid public interface: {name}")
        calls = tuple(row.get("depends",[]))
        if len(set(calls)) != len(calls) or name in calls:
            raise ValueError(f"duplicate or circular link in {name}")
        modules[name] = Module(name,base,entry,public,calls,tests,line(row["responsibility"]),line(row["caveat"]) if row.get("caveat") else "")
    for m in modules.values():
        if not set(m.calls).issubset(modules):
            raise ValueError(f"undeclared dependency in {m.name}")
    unmapped = data.get("unmapped_files","error")
    if not isinstance(unmapped,str) or unmapped not in {"error","warn"}:
        raise ValueError("unmapped_files must be 'error' or 'warn'")
    return Manifest(root,modules, policy_files(root,data.get("exceptions",[])), policy_files(root,data.get("urgent_legacy",[]),True), sha256(manifest_bytes).hexdigest(), library_rules(data.get("libraries",[]),modules), unmapped, test_directory(root,data.get("test_command")))

def test_directory(root, args):
    if args is None:
        return None
    if (not isinstance(args,list) or len(args)!=6
        or args[:5]!=["python","-m","unittest","discover","-s"]):
        raise ValueError("test_command must be: python -m unittest discover -s <folder>")
    path=args[-1]
    confined(root,path)
    if path.split("/")[0].startswith(".") or path.startswith("-"):
        raise ValueError("test_command must point to a visible project folder")
    return path


def library_rules(rows, modules: dict) -> dict:
    """Per-library import policy: only the listed modules may import the library."""
    rules = {}
    if not isinstance(rows,list):
        raise ValueError("libraries must be a list")
    for row in rows:
        if not isinstance(row,dict):
            raise ValueError("each libraries item must be an object")
        lib = row.get("name")
        if not isinstance(lib,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*",lib) or lib in rules:
            raise ValueError(f"invalid or duplicate library: {lib!r}")
        allowed = row.get("allowed")
        if (not isinstance(allowed,list) or not allowed or any(not isinstance(m,str) for m in allowed)
            or len(set(allowed))!=len(allowed) or not set(allowed).issubset(modules)):
            raise ValueError(f"invalid allowed modules for library {lib}")
        rules[lib] = {"allowed":frozenset(allowed),"reason":line(row["reason"]) if row.get("reason") else ""}
    return rules

def policy_files(root: Path, rows: list, emergency=False) -> dict:
    policy = {}
    for e in rows:
        p = e["path"]
        if p in policy or not confined(root,p).is_file():
            raise ValueError(f"exception requires a unique exact path that exists: {p}")
        line(e["reason"])
        if emergency:
            line(e["issue"])
            if date.fromisoformat(e["until"]) < date.today():
                raise ValueError(f"emergency exception has expired: {p}")
        elif e["kind"] not in EXCEPTIONS:
            raise ValueError(f"invalid exception type: {p}")
        policy[p] = e
    return policy

def with_header(source: str, header: str) -> str:
    """Never shift shebang/encoding declarations nor stack duplicate generated maps."""
    if START in source or END in source:
        if source.count(START)!=1 or source.count(END)!=1:
            raise ValueError("duplicate or incomplete header marker")
        a, b = source.index(START), source.index(END)
        if a>b:
            raise ValueError("invalid header order")
        return source[:a]+header+source[b+len(END):]
    lines = source.splitlines(keepends=True)
    offset = 0
    for i,text in enumerate(lines[:2]):
        if (i==0 and text.startswith("#!")) or (text.startswith("#") and re.search(r"coding[:=]\s*[-\w.]+",text)):
            offset=i+1
    return "".join(lines[:offset])+header+"\n\n"+"".join(lines[offset:])
