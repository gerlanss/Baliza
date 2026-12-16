"""Cópias efêmeras independentes para testes confiáveis. Nunca compartilhamos links."""
from pathlib import PurePosixPath
import json
import os
import re
import stat
import time

from .manifest import confined

_CONFIG = frozenset({"package.json","tsconfig.json","jsconfig.json","pytest.ini",
                     "pyproject.toml","setup.cfg","tox.ini"})


def _package(source):
    if not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+(?:/[\w./-]+)?",source):
        return None
    chunks = source.split("/")
    name = chunks[:2] if source.startswith("@") else chunks[:1]
    if name[0] in {".",".."} or any(c in {".",".."} for c in name):
        return None
    return "/".join(name)


def _modules(project, tests):
    """Somente pacotes locais usados pela árvore de imports. Sem instalação ou links."""
    pending, seen, packages = list(tests), set(), set()
    while pending:
        path = pending.pop()
        if path in seen or path not in project.records:
            continue
        seen.add(path)
        if path.endswith((".ts",".tsx",".mts",".cts",".jsx")):
            packages.add("tsx")
        for item in project.records[path]["imports"]:
            name = _package(item["source"])
            if name:
                packages.add(name)
        pending.extend(r["path"] for r in project.by_file.get(path,()))
    done = set()
    while packages:
        name = packages.pop()
        if name in done:
            continue
        done.add(name)
        if len(done)>512:
            raise ValueError("dependências demais para o ensaio isolado")
        package = confined(project.root,"node_modules/"+name)
        if not package.is_dir():
            continue
        manifest = confined(project.root,"node_modules/"+name+"/package.json")
        if not manifest.is_file() or manifest.stat().st_size>1024*1024:
            continue
        spec = json.loads(manifest.read_bytes())
        for field in ("dependencies","optionalDependencies","peerDependencies"):
            group = spec.get(field,{})
            if not isinstance(group,dict):
                raise ValueError("dependências inválidas")
            packages.update(n for n in group if _package(n)==n)
        yield package


class Inputs:
    def __init__(self, project, tests, deadline):
        self.data, self.deadline, self.size = {}, deadline, 0
        for path,text in project.files.items():
            parts = PurePosixPath(path).parts
            if any(part.startswith(".") for part in parts) or (
                    path not in project.records and parts[-1] not in _CONFIG):
                continue
            self.add(path,text.encode("utf8"))
        if any(not t.endswith(".py") for t in tests):
            for folder in _modules(project,tests):
                pending = [folder]
                while pending:
                    directory = pending.pop()
                    for entry in directory.iterdir():
                        if entry.name.startswith(".") or entry.name in {"node_modules","coverage"}:
                            continue
                        meta = entry.lstat()
                        if stat.S_ISLNK(meta.st_mode) or getattr(meta,"st_reparse_tag",0):
                            raise ValueError("link de dependência incompatível com a cópia isolada")
                        if stat.S_ISDIR(meta.st_mode):
                            pending.append(entry)
                        elif stat.S_ISREG(meta.st_mode):
                            if meta.st_size>32*1024*1024:
                                raise ValueError("dependência excede o limite individual")
                            path=entry.relative_to(project.root).as_posix()
                            self.add(path,entry.read_bytes(),bool(meta.st_mode & 0o111))
        if any(p not in self.data for p in tests):
            raise ValueError("arquivo de teste fora da cópia isolada")

    def add(self, name, data, executable=False):
        self.size+=len(data)
        if self.size>128*1024*1024 or len(self.data)>=30000:
            raise ValueError("cópia de mutação acima do orçamento")
        if time.monotonic()>=self.deadline:
            raise TimeoutError
        self.data[name]=(data,executable)

    def materialize(self, folder, path=None, source=None):
        # A pasta é nova a cada execução. Um teste anterior não pode preparar o próximo.
        for name,(data,executable) in self.data.items():
            if time.monotonic()>=self.deadline:
                raise TimeoutError
            p=folder/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(source.encode("utf8") if name==path else data)
            if executable and os.name!="nt":
                p.chmod(0o700)


def environment(folder):
    keys = ("PATH","SystemRoot","WINDIR","COMSPEC","PATHEXT","LANG","LC_ALL","PROCESSOR_ARCHITECTURE")
    env={k:os.environ[k] for k in keys if k in os.environ}
    env.update({k:str(folder) for k in ["HOME","USERPROFILE","TEMP","TMP","TMPDIR","LOCALAPPDATA","APPDATA"]})
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",PYTHONDONTWRITEBYTECODE="1",NODE_ENV="test",
               NEXT_TELEMETRY_DISABLED="1",TSX_DISABLE_CACHE="1")
    return env
