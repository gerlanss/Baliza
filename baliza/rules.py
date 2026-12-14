"""Deterministic line, naming and import rules for the Python pilot."""
import ast
import re
import os
from dataclasses import dataclass,asdict
from pathlib import PurePosixPath
from .manifest import Manifest, Module, with_header
from .git_scope import before
from .import_forms import dynamics, entry_reexports, package_target, source_relative_path

WARNING, LIMIT = 700, 1000
GENERIC = re.compile(r"(?i)(?:^|[_-])(?:parte|part|chunk|section|misc|helpers?|utils?|modulo|module|arquivo|file|novo|new)[_-]?\d*(?:$|[_-])|^\d+(?:$|[_-])|[_-]0\d+$")

@dataclass(frozen=True, order=True)
class Finding:
    severity: str
    rule: str
    path: str
    note: str

def names_and_lines(man: Manifest, path: str, text: str, changed: set[str], ref: str|None, findings: list):
    old=before(man.workspace,ref,path) if path in changed and ref else None
    if path in changed and (old is None and ref is not None) and path not in man.exclude and GENERIC.search(PurePosixPath(path).stem):
        findings.append(Finding("erro","nome_generico",path,"Nomeie pela responsabilidade do domínio em vez de uso genérico ou sequência."))
    n=len(text.splitlines())
    if path in man.exclude:
        return
    if n>LIMIT:
        legacy = old is not None and len(old.splitlines())>LIMIT
        if path not in changed:
            f=Finding("dívida","legado_pendente",path,f"{n} linhas; desmembrar em tarefa própria com teste de caracterização.")
        elif legacy and path in man.urgent and n<=len(old.splitlines()):
            f=Finding("aviso","legado_emergencial",path,f"{n} linhas; exceção temporária {man.urgent[path]['issue']}; o desmembramento continua obrigatório.")
        else:
            f=Finding("erro","legado_desmembrar" if legacy else "teto_linhas",path,f"{n} linhas; teto {LIMIT}. Separe responsabilidades e atualize testes/vínculos.")
        findings.append(f)
    elif n>=WARNING and path in changed:
        findings.append(Finding("aviso","tamanho",path,f"{n} linhas; considere divisão por responsabilidade antes de {LIMIT}."))

def targets(tree: ast.AST, module: str, package: bool):
    current = module if package else module.rpartition(".")[0]
    for stmt in ast.walk(tree):
        if isinstance(stmt,ast.Import):
            for alias in stmt.names:
                yield alias.name, None, stmt.lineno
        elif isinstance(stmt,ast.ImportFrom):
            if stmt.level:
                base=package_target(current,stmt.level,stmt.module or "")
            else:
                base=stmt.module or ""
            for alias in stmt.names:
                yield base, alias.name, stmt.lineno

def exports_defined(tree: ast.Module) -> set[str]:
    names=set()
    for stmt in tree.body:
        if isinstance(stmt,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            names.add(stmt.name)
        elif isinstance(stmt,(ast.Import,ast.ImportFrom)):
            names.update(a.asname or a.name.split(".")[0] for a in stmt.names if a.name!="*")
        elif isinstance(stmt,(ast.Assign,ast.AnnAssign)):
            ts=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]
            names.update(t.id for t in ts if isinstance(t,ast.Name))
    return names

def private_attribute_uses(tree: ast.Module, external_ports: dict[str,Module], path: str):
    # Explain only direct attributes on names bound by top-level imports. Rebound
    # names are skipped to avoid false positives; dynamic import/getattr isn't inferred.
    other_writes={n.id for n in ast.walk(tree) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Store)}
    for stmt in tree.body:
        if not isinstance(stmt,ast.Import):
            continue
        for alias in stmt.names:
            if alias.name not in external_ports:
                continue
            port=external_ports[alias.name]
            exposed=alias.asname or alias.name.split(".")[0]
            if exposed in other_writes or "." in alias.name and not alias.asname:
                continue
            for node in ast.walk(tree):
                if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id==exposed and node.attr not in port.public:
                    yield Finding("erro","atributo_privado",path,f"Linha {node.lineno}: {port.name}.{node.attr} não pertence ao contrato público.")

def dotted(path: str) -> str:
    q=path.removesuffix(".py").replace("/",".")
    return q.removesuffix(".__init__")

def cycle_findings(graph: dict[str,set[str]]) -> list[Finding]:
    seen=set()
    active=set()
    stack=[]
    out=[]
    def walk(n):
        seen.add(n);active.add(n);stack.append(n)
        for t in sorted(graph.get(n,())):
            if t not in seen:
                walk(t)
            elif t in active:
                members=stack[stack.index(t):]+[t]
                out.append(Finding("erro","ciclo",n," → ".join(members)))
        stack.pop();active.remove(n)
    for n in sorted(graph):
        if n not in seen:
            walk(n)
    return out

def check(man: Manifest, changed: set[str], ref: str|None, audit=False):
    required={m.entry for m in man.modules.values()}
    code_paths=set()
    for m in man.modules.values():
        code_paths|={p.relative_to(man.workspace).as_posix() for p in man.path(m.root).rglob("*.py") if "__pycache__" not in p.parts}
    indexed={dotted(p):p for p in sorted(code_paths-man.exclude.keys())}
    graph={p:set() for p in indexed.values()}
    findings=[]
    for path in sorted(code_paths|changed):
        if not path.endswith(".py") or not man.path(path).is_file():
            continue
        text=man.path(path).read_text(encoding="utf-8")
        names_and_lines(man,path,text,changed,ref,findings)
        if path in man.exclude:
            continue
        src=man.match(path)
        if src is None:
            listed = any(path == t or path.startswith(t+"/") for m in man.modules.values() for t in m.tests)
            if not listed:
                findings.append(Finding("erro","fora_do_manifesto",path,"Declare a fronteira do módulo ou o caminho de testes no manifesto."))
            continue
        if path in required and with_header(text,man.header(src))!=text:
            findings.append(Finding("erro","mapa_desatualizado",path,"Rode a geração explícita do cabeçalho a partir do manifesto."))
        try: tree=ast.parse(text,filename=path)
        except SyntaxError as e:
            findings.append(Finding("erro","sintaxe",path,f"Linha {e.lineno}: {e.msg}"))
            continue
        if path in required:
            missing=src.public-exports_defined(tree)
            if missing:
                findings.append(Finding("erro","export_inexistente",path,"Símbolo(s) declarado(s) e não definido(s): "+", ".join(sorted(missing))))
        external_ports={dotted(m.entry):m for m in man.modules.values() if m.name!=src.name}
        findings.extend(private_attribute_uses(tree,external_ports,path))
        pkg = dotted(path) if path.endswith("/__init__.py") else dotted(path).rpartition(".")[0]
        if path in required:
            for lineno, local, imported in entry_reexports(tree, src.public):
                findings.append(Finding("erro","reexport_privado",path,f"Linha {lineno}: {local} expõe {imported}; defina uma operação pública em vez de criar um alias privado."))
        for base, sym, num in targets(tree,dotted(path),path.endswith("/__init__.py")):
            check_named(man,indexed,graph,findings,src,path,base,sym,num)
        for ref_call in dynamics(tree,pkg):
            if ref_call.kind=="file":
                check_file_loader(man,graph,findings,src,path,ref_call)
            elif ref_call.module is None:
                findings.append(Finding("erro","import_dinamico_indeterminado",path,f"Linha {ref_call.line}: use nome literal verificável ou um import estático no contrato."))
            else:
                check_named(man,indexed,graph,findings,src,path,ref_call.module,ref_call.attribute,ref_call.line)
    return [asdict(f) for f in sorted(set(findings+cycle_findings(graph)))]


def check_named(man,indexed,graph,findings,src,path,base,sym,num):
    if base is None:
        findings.append(Finding("erro","import_relativo_invalido",path,f"Linha {num}: o import sai da raiz do pacote Python."))
        return
    candidate = f"{base}.{sym}" if sym else base
    dst_path=indexed.get(candidate) or indexed.get(base)
    pkg_owner=next((m for m in man.modules.values() if base==dotted(m.entry) or base.startswith(dotted(m.entry)+".")),None)
    dst=man.match(dst_path) if dst_path else pkg_owner
    if dst is None:
        return
    if dst_path and dst_path!=path:
        graph[path].add(dst_path)
    if src.name==dst.name:
        return
    if dst.name not in src.calls:
        findings.append(Finding("erro","fronteira",path,f"Linha {num}: {src.name} não pode chamar {dst.name}."))
    if base!=dotted(dst.entry) or (sym is not None and (sym not in dst.public or candidate in indexed)):
        findings.append(Finding("erro","interface_privada",path,f"Linha {num}: use o contrato público de {dst.name}, não {candidate}."))


def check_file_loader(man,graph,findings,src,path,reference):
    raw=source_relative_path(reference.file,path)
    def fail(rule,note):
        findings.append(Finding("erro",rule,path,f"Linha {reference.line}: {note}"))
    if not raw or "\\" in raw or re.match(r"^[a-zA-Z]:",raw) or raw.startswith("/") or "\x00" in raw:
        fail("import_caminho_indeterminado","use import pelo nome do pacote em vez de caminho não verificável.")
        return
    # Walk the raw path first: normalization must not erase a link before it is checked.
    parts=[]
    try:
        for part in PurePosixPath(raw).parts:
            if part=="..":
                if not parts:
                    raise ValueError("caminho fora da raiz")
                parts.pop()
            elif part!=".":
                parts.append(part)
                man.path("/".join(parts))
        normalized="/".join(parts)
        target=man.path(normalized)
        if not target.is_file() or target.suffix!=".py":
            raise ValueError("arquivo Python não encontrado")
    except (OSError,ValueError):
        fail("import_caminho_nao_confiavel","o caminho não aponta para arquivo Python regular e confinado.")
        return
    # On case-insensitive hosts, a different spelling does not create a second owner.
    actual=next((p for p in graph if os.path.normcase(p)==os.path.normcase(normalized)),normalized)
    dst=man.match(actual)
    if dst is None or dst.name!=src.name:
        fail("import_por_caminho","importe pelo nome da interface pública; o arquivo não pertence ao módulo de origem.")
    elif actual in graph and actual!=path:
        graph[path].add(actual)
