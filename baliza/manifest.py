"""Manifest reading, workspace confinement, and generated module maps."""
from dataclasses import dataclass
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

    def path(self, item: str) -> Path:
        return confined(self.workspace, item)

    def match(self, p: str) -> Module | None:
        return next((m for m in self.modules.values() if p.startswith(m.root + "/")), None)

    def header(self, mod: Module) -> str:
        incoming = sorted(m.name for m in self.modules.values() if mod.name in m.calls)
        def fmt(s): return ", ".join(s) if s else "—"
        return "\n".join([START, f"# Módulo: {mod.name}",
          f"# Responsabilidade: {mod.responsibility}", f"# Entrada: {mod.entry}",
          f"# Chamado por: {fmt(incoming)}", f"# Pode chamar: {fmt(mod.calls)}",
          f"# Testes: {fmt(mod.tests)}", f"# Atenção: {mod.caveat or '—'}", END])

def confined(root: Path, item: str) -> Path:
    if not isinstance(item, str) or not item or "\\" in item or item.startswith("/") or re.match(r"^[a-zA-Z]:", item):
        raise ValueError(f"caminho inválido: {item!r}")
    pos = PurePosixPath(item)
    if str(pos) != item or any(x in (".", "..") for x in item.split("/")):
        raise ValueError(f"caminho não canônico: {item!r}")
    p = root
    for part in pos.parts:
        p /= part
        try:
            metadata = p.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1):
            raise ValueError(f"link de filesystem fora do escopo do piloto: {item}")
    if not p.resolve().is_relative_to(root):
        raise ValueError(f"caminho fora do workspace: {item}")
    return p

def line(s) -> str:
    if not isinstance(s,str) or not s.strip() or any(c in s for c in "\r\n\x00"):
        raise ValueError("descrição tem que caber em uma linha")
    return s.strip()

def load(workspace: Path) -> Manifest:
    root = workspace.resolve()
    manifest_bytes = confined(root, "architecture.json").read_bytes()
    data = json.loads(manifest_bytes.decode("utf-8"))
    if not isinstance(data,dict) or data.get("schema") != 1 or not isinstance(data.get("modules"),list):
        raise ValueError("manifesto architecture.json, versão 1, esperado")
    modules = {}
    for row in data["modules"]:
        name, base, entry = row["name"], row["root"], row["entry"]
        if not VALID_ID.fullmatch(name) or name in modules:
            raise ValueError(f"módulo inválido ou duplicado: {name}")
        if any(base == m.root or base.startswith(m.root+"/") or m.root.startswith(base+"/") for m in modules.values()):
            raise ValueError(f"fronteiras sobrepostas: {base}")
        if not confined(root,base).is_dir() or not confined(root,entry).is_file() or not entry.startswith(base+"/") or PurePosixPath(entry).name != "__init__.py":
            raise ValueError(f"entrada {entry} deve ser __init__.py interno ao módulo")
        tests = tuple(row["tests"])
        if not tests or not all(confined(root,p).exists() for p in tests):
            raise ValueError(f"caminho de testes ausente em {name}")
        public = frozenset(row["public"])
        if not public or not all(VALID_ID.fullmatch(s) for s in public):
            raise ValueError(f"interface pública inválida: {name}")
        calls = tuple(row.get("depends",[]))
        if len(set(calls)) != len(calls) or name in calls:
            raise ValueError(f"vínculo repetido ou circular em {name}")
        modules[name] = Module(name,base,entry,public,calls,tests,line(row["responsibility"]),line(row["caveat"]) if row.get("caveat") else "")
    for m in modules.values():
        if not set(m.calls).issubset(modules):
            raise ValueError(f"dependência não declarada em {m.name}")
    return Manifest(root,modules, policy_files(root,data.get("exceptions",[])), policy_files(root,data.get("urgent_legacy",[]),True), sha256(manifest_bytes).hexdigest())

def policy_files(root: Path, rows: list, emergency=False) -> dict:
    policy = {}
    for e in rows:
        p = e["path"]
        if p in policy or not confined(root,p).is_file():
            raise ValueError(f"exceção exige caminho exato existente e único: {p}")
        line(e["reason"])
        if emergency:
            line(e["issue"])
            if date.fromisoformat(e["until"]) < date.today():
                raise ValueError(f"exceção emergencial expirada: {p}")
        elif e["kind"] not in EXCEPTIONS:
            raise ValueError(f"tipo de exceção inválido: {p}")
        policy[p] = e
    return policy

def with_header(source: str, header: str) -> str:
    """Never shift shebang/encoding declarations nor stack duplicate generated maps."""
    if START in source or END in source:
        if source.count(START)!=1 or source.count(END)!=1:
            raise ValueError("marcador de cabeçalho duplicado/incompleto")
        a, b = source.index(START), source.index(END)
        if a>b:
            raise ValueError("ordem do cabeçalho inválida")
        return source[:a]+header+source[b+len(END):]
    lines = source.splitlines(keepends=True)
    offset = 0
    for i,text in enumerate(lines[:2]):
        if (i==0 and text.startswith("#!")) or (text.startswith("#") and re.search(r"coding[:=]\s*[-\w.]+",text)):
            offset=i+1
    return "".join(lines[:offset])+header+"\n\n"+"".join(lines[offset:])
