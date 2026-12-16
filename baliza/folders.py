"""Agrupe fontes vizinhas apenas quando nome, relações e testes sustentarem a mudança."""
from collections import defaultdict
import keyword
from pathlib import PurePosixPath, PureWindowsPath
import re
import sys

from . import validation
from .manifest import confined
from .note_sync import _eligible
from .portable import _TEST, _WEB
from .source_links import graph

_GENERIC = set("""app api actions api async base common component components core data db default domain
helper helpers http index internal main model models module modules new old public private repository
route routes schema script service services shared store test tests types ui util utils view views
cache client server config lib use base common generic misc part file handler handlers controller
controllers pagina tela formulario modulo modulos modelo dados rotas geral comum utilitarios""".split())
_FRAMEWORK = set("""pages app routes migrations screens generated fixtures templates public static
vendor build dist node_modules bin scripts assets __tests__""".split())
_TOKEN = re.compile(r"[A-Z]+(?=[A-Z][a-z]|$)|[A-Z]?[a-z]+|[0-9]+")
_STEM = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{1,100}\Z")


def _words(stem):
    return [word.lower() for part in re.split("[_.-]",stem) for word in _TOKEN.findall(part)]


def _topic(name):
    return bool(re.fullmatch(r"[a-z]{3,40}",name) and name not in _GENERIC | _FRAMEWORK
                and not keyword.iskeyword(name) and name not in sys.stdlib_module_names
                and not PureWindowsPath(name).is_reserved())


def _parts(path, project):
    p = PurePosixPath(path)
    if (not _STEM.fullmatch(p.stem) or not _eligible(path,project.files[path])
            or p.stem.endswith((".stories",".config",".spec",".test"))
            or any(s.lower() in _FRAMEWORK for s in p.parent.parts)):
        return []
    if p.suffix == ".py" and (not p.stem.isidentifier() or "architecture.json" in project.files):
        return []
    tokens = _words(p.stem)
    parents = [v.lower() for v in p.parent.parts]
    # O arquivo conserva seu nome. Reconheça um prefixo já presente na pasta.
    for size in range(min(len(parents),len(tokens)),0,-1):
        if parents[-size:]==tokens[:size]:
            tokens=tokens[size:]
            break
    if tokens and tokens[0] in parents:
        return []
    if len(tokens)<2 or not _topic(tokens[0]):
        return []
    return tokens


def _covered(links, path, tests):
    """Admita uma importação direta da suíte ou um único intermediário de produção."""
    refs = links[path]
    if tests.intersection(refs["tests"]):
        return True
    return any(tests.intersection(links[caller]["tests"]) for caller in refs["used_by"])


def _cohesive(group, links):
    # Um índice ou uma bateria de testes que apenas importa tudo não prova coesão.
    files = set(group)
    seen, pending = set(), [min(files)]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        row = links[current]
        pending.extend(files.intersection(row["imports"]+row["used_by"])-seen)
    return seen == files


def _free(project, folder, occupied):
    if folder.name.casefold() in {k.casefold() for k in sys.builtin_module_names}:
        return False
    parent = confined(project.root,str(folder.parent)) if folder.parent.parts else project.root
    if not parent.is_dir():
        return False
    # Não assuma a propriedade de uma pasta existente ou de um módulo homônimo.
    if parent not in occupied:
        occupied[parent] = {p.name.split(".")[0].casefold() for p in parent.iterdir()}
    return folder.name.casefold() not in occupied[parent]


def selected_tests(project, command):
    """Não use um teste unitário isolado para justificar movimentos fora do seu alcance."""
    runner = validation.runner(command)
    tests = {p for p in project.records if _TEST.search(p)}
    if runner == "unittest":
        if command[1:5]==["-I","-B","-c",validation.RUNNER]:
            root = command[-1]
        else:
            if "discover" not in command or "unittest" not in command:
                return set()
            args = list(command[command.index("discover")+1:])
            root = "."
            while args:
                item = args.pop(0)
                if item in {"-s","--start-directory"} and args:
                    root = args.pop(0)
                elif item not in {"-v","-q","--verbose","--quiet"}:
                    return set()
        root = root.replace("\\","/").removeprefix("./").rstrip("/")
        return {p for p in tests if p.endswith(".py") and PurePosixPath(p).name.startswith("test")
                and (root in ("",".") or p.startswith(root+"/"))}
    if runner == "pytest":
        args = list(command[1:])
        if "pytest" in args:
            args = args[args.index("pytest")+1:]
        if any(arg not in {"-q","-v","--quiet","--verbose","tests","tests/","."} for arg in args):
            return set()
        return {p for p in tests if p.endswith(".py") and (not {"tests","tests/"}.intersection(args)
                                                            or p.startswith("tests/"))}
    if runner in {"node:test","tsx"} and "--test" in command:
        args = command[command.index("--test")+1:]
        if any(a.startswith("-") for a in args):
            return set()
        return tests.intersection(a.replace("\\","/").removeprefix("./") for a in args)
    return set()


def _folders(folder, group, links):
    """Uma divisão só é útil se separa um subconjunto próprio e conectado.

    Cada passo reduz o número de arquivos e consome um segmento do nome.
    A pilha evita depender da profundidade de recursão do interpretador.
    """
    targets = {}
    pending = [(folder,group,1)]
    while pending:
        parent, files, level = pending.pop()
        branches = defaultdict(dict)
        for path, words in files.items():
            if len(words) > level+1 and _topic(words[level]) and words[level] not in parent.parts:
                branches[words[level]][path] = words
        assigned = set()
        for label, members in branches.items():
            if 2 <= len(members) < len(files) and _cohesive(members,links):
                pending.append((parent/label,members,level+1))
                assigned.update(members)
        for path in sorted(files.keys()-assigned):
            targets[path] = str(parent/PurePosixPath(path).name)
    return targets


def _flat_web(project):
    """Só considere Python plano, separado de uma única interface no navegador."""
    if project.missing or {"architecture.json", "setup.py", "setup.cfg"}.intersection(project.files):
        return set()
    modules, front = set(), defaultdict(set)
    for path in project.records:
        p = PurePosixPath(path)
        if _TEST.search(path) or any(part.startswith(".") for part in p.parts):
            continue
        if p.suffix == ".py":
            if (p.parent.parts or not _STEM.fullmatch(p.stem) or not p.stem.isidentifier()
                    or keyword.iskeyword(p.stem) or p.stem in sys.stdlib_module_names
                    or p.stem == "conftest" or not _eligible(path, project.files[path])):
                return set()
            modules.add(path)
        elif p.suffix in (*_WEB, ".html", ".css") and p.parent.parts:
            front[p.parts[0]].add(p.suffix)
        else:
            return set()
    if len(modules) < 4 or len(front) != 1:
        return set()
    folder, extensions = next(iter(front.items()))
    if (folder.lower() not in {"web", "frontend", "client", "ui", "public", "static", "www"}
            or ".html" not in extensions or len(extensions) < 2
            or len({p.casefold() for p in modules}) != len(modules)):
        return set()
    return modules


def _backend(modules, links, tests, changed):
    """A entrada e os testes não podem ser a única ligação entre os módulos."""
    if any(not modules.issuperset(links[p]["used_by"] + links[p]["imports"]) for p in modules):
        return
    entries = {p for p in modules if not links[p]["used_by"]}
    if len(entries) != 1:
        return
    entry = entries.pop()
    group = modules - {entry}
    if changed is not None and not changed.intersection(group):
        return
    direct = group.intersection(links[entry]["imports"])
    reached, pending = set(), list(direct)
    while pending:
        path = pending.pop()
        if path not in reached:
            reached.add(path)
            pending.extend(group.intersection(links[path]["imports"]) - reached)
    if reached != group or not all(_covered(links, p, tests) for p in group):
        return
    # Um módulo isolado só acompanha o núcleo se for dependência direta da entrada.
    core = {p for p in group if not group.isdisjoint(links[p]["imports"] + links[p]["used_by"])}
    if len(core) >= 3 and group - core <= direct and _cohesive(core, links):
        return {p: "backend/" + p for p in sorted(group)}


def proposals(project, tests, changed=None):
    """Escolha uma responsabilidade por lote e crie subpastas só para subgrupos próprios."""
    if project.skipped or not tests:
        return
    occupied = {}
    groups = defaultdict(dict)
    counts = defaultdict(int)
    for path in sorted(project.records):
        p = PurePosixPath(path)
        if _eligible(path,project.files[path]) and p.name!="__init__.py":
            counts[p.parent,p.suffix==".py"] += 1
        tokens = _parts(path,project)
        if tokens:
            groups[p.parent, tokens[0], p.suffix==".py"][path] = tokens
    peers = [(key,files) for key,files in groups.items() if 2 <= len(files)
             and (changed is None or changed.intersection(files))]
    flat = _flat_web(project)
    if not peers and not flat:
        return
    links = graph(project)
    for (parent,topic,python),group in sorted(peers,key=lambda r:(-len(r[1]),str(r[0]))):
        if not _cohesive(group,links) or not all(_covered(links,p,tests) for p in group):
            continue
        folder = parent/topic
        if parent.parts and parent.name in _words(PurePosixPath(min(group)).stem) and len(group)==counts[parent,python]:
            continue
        if not _free(project,folder,occupied):
            continue
        if python and parent.parts and str(parent)!="src" and str(parent/"__init__.py") not in project.records:
            continue
        yield _folders(folder,group,links)
    if flat:
        moves = _backend(flat, links, tests, changed)
        if moves and _free(project, PurePosixPath("backend"), occupied):
            yield moves
