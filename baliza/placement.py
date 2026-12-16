"""Orientar a escolha de pastas antes da primeira escrita, sem criar uma árvore vazia."""
from hashlib import sha256
import os
from pathlib import PurePosixPath

from .code_docs import _GENERATED
from .portable import _TEST

# As sugestões nunca repetem texto arbitrário do projeto no contexto do agente.
_LAYOUT = ("src", "backend", "server", "frontend", "web", "lib", "packages", "apps", "app")
_ENTRY = {"app", "main", "server", "index", "run", "manage", "wsgi", "asgi"}
_SUFFIX = (".py", ".js", ".ts", ".mjs", ".cjs", ".tsx", ".jsx")


def language():
    return "en" if os.environ.get("BALIZA_LANGUAGE","").lower()=="en" else "pt"


def guidance(root, *, lang=None):
    """Só sondas locais de custo constante. Nunca indexe o projeto no início de sessão."""
    english = (lang or language())=="en"
    existing=[]
    try:
        for name in _LAYOUT:
            path=root/name
            if path.is_dir() and not path.is_symlink() and path.resolve()==path:
                existing.append(name+"/")
        python=any((root/p).is_file() for p in ("app.py","main.py","server.py","pyproject.toml"))
        declared=(root/"architecture.json").exists()
    except (OSError,RuntimeError):
        existing,python,declared=[],False,True
    if declared:
        return ("Before creating files, follow architecture.json and existing packages. Group by responsibility. "
                "Nest only cohesive subgroups." if english else
                "Antes de criar arquivos, siga architecture.json e os pacotes existentes. "
                "Agrupe por responsabilidade e crie subpastas só para subgrupos coesos.")
    if existing:
        places=", ".join(existing[:2])
        return (f"Before writing, follow the layout in {places}. Group modules by responsibility "
                "outside the root. Nest only cohesive subgroups." if english else
                f"Antes de escrever, siga a estrutura de {places}. Agrupe módulos por responsabilidade "
                "fora da raiz. Crie subpastas só para subgrupos coesos.")
    if python:
        return ("Before writing, keep entry points and config at root. Group Python modules in a package "
                "by responsibility. Keep business rules out of the router. Put formatted UI sources in web/ "
                "if needed. Nest only cohesive groups." if english else
                "Antes de escrever, deixe entradas e configuração na raiz. Agrupe módulos Python em pacote por "
                "responsabilidade. Separe as regras do roteador. Se houver interface, use fontes formatadas em "
                "web/. Aninhe só grupos coesos.")
    return ("Before writing, follow existing conventions. Keep entry points and config at root. "
            "Group modules in folders by responsibility. Nest only cohesive groups." if english else
            "Antes de escrever, siga as convenções existentes. Mantenha entradas e configuração na raiz. "
            "Agrupe módulos por responsabilidade em pastas. Aninhe só grupos coesos.")


def startup(root, event):
    """Acople a orientação ao evento normal de uma integração válida, sem novo aviso."""
    if event.get("source")=="resume":
        return ""
    try:
        if not (root/".baliza/integration/last.json").is_file():
            return ""
        from .note_sync import _stamp
        state,_=_stamp(root,remove=False)
        return guidance(root) if state=="ready" else ""
    except (OSError,ValueError,KeyError,TypeError,RecursionError,RuntimeError):
        return ""


def audit(project):
    """Um único grupo estável por entrada. Conexões importam mais que o número de arquivos."""
    if project.skipped or "architecture.json" in project.files:
        return
    roots={}
    for p in project.records:
        if "/" in p or not p.endswith(_SUFFIX) or _TEST.search(p) or p.startswith((".", "_")):
            continue
        name=PurePosixPath(p)
        if "." in name.stem or _GENERATED.search(project.files[p][:1024]):
            continue
        roots.setdefault(name.suffix==".py",set()).add(p)
    for paths in roots.values():
        entries={p for p in paths if PurePosixPath(p).stem in _ENTRY}
        if len(entries)!=1 or len(paths)<4:
            continue
        entry=next(iter(entries))
        from .source_links import graph
        links=graph(project)
        direct=set(links[entry]["imports"]) & paths - entries
        if len(direct)<2:
            continue
        group=direct.union(*(set(links[p]["imports"]) & paths for p in direct))-entries
        if len(group)<3:
            continue
        note=("Several related modules sit at root. Keep the entry point there and group the rest "
              "in a package by responsibility. Check imports and tests." if language()=="en" else
              "Módulos relacionados na raiz. Mantenha a entrada e agrupe o restante por "
              "responsabilidade em um pacote. Confira imports e testes.")
        yield dict(rule="modulos_na_raiz",path=entry,line=1,confidence="high",note=note,
                   related=[dict(path=p,line=1) for p in sorted(group)[:12]],
                   key=sha256(("modulos_na_raiz:"+entry).encode()).hexdigest())
