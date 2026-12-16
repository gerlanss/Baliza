"""Planejar uma mudança de estrutura e validá-la dentro da transação da integração."""
from codecs import BOM_UTF8
import json
from pathlib import PurePosixPath

from . import evidence, folders, integration as tx, link_note, map_sync, note_sync, validation
from .git_scope import scope
from .install import encoded
from .portable import Project, MAX_BYTES, MAX_FILES, read
from .project_map import MAP, generate
from .source_links import graph


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _directories(moves):
    result = set()
    for old, new in moves.items():
        parent = PurePosixPath(old).parent
        for folder in PurePosixPath(new).parents:
            if folder == parent:
                break
            result.add(str(folder))
    return sorted(result,key=lambda s:(s.count("/"),s))


def _rewritten(project, moves):
    """Recalcule as duas pontas das referências. Não aceite uma perda de aresta."""
    from . import move_notes
    python = next(iter(moves)).endswith(".py")
    if python:
        from .move_python import rewrite
    else:
        from .move_web import rewrite
    edits = move_notes.rewrite(project,moves,rewrite(project,moves))
    files = {moves.get(p,p):edits.get(p,t) for p,t in project.files.items()}
    if python:
        files.update({f"{d}/__init__.py":"" for d in _directories(moves)})
    _check(len(files)<=MAX_FILES and sum(len(t.encode()) for t in files.values())<=MAX_BYTES,
           "o movimento excederia o limite do índice")
    updated = Project(project.root,snapshot=(files,[]),reuse=project)
    _check(not updated.missing, "import local não resolvido")
    links = graph(updated)
    for old, row in graph(project).items():
        new = moves.get(old,old)
        wanted = sorted(moves.get(p,p) for p in row["imports"])
        _check(links[new]["imports"]==wanted, f"dependências diferentes em {old}")
    return updated,links


def _plan(project, moves, protected):
    root = project.root
    state, guards = note_sync._stamp(root,remove=False)
    _check(state=="ready", "a organização requer uma integração íntegra e aceita")
    record = map_sync._validated_record(root,guards[tx.RECEIPT],guards[MAP])
    _check(not set(record["before"]).intersection(moves),
           "origem necessária para reverter uma extração ou anotação anterior")
    _check(not protected.intersection(moves), "uma entrada protegida seria movida")
    if next(iter(moves)).endswith(".py"):
        _check(guards["architecture.json"] is None, "contrato de módulos declarado")
    for folder in _directories(moves):
        _check(not tx.safe(root,folder).exists(), f"pasta de destino já existe: {folder}")
    updated, links = _rewritten(project,moves)
    before, after = guards.copy(), guards.copy()
    origins = {new:old for old,new in moves.items()}
    files = updated.files.copy()
    folded = set()
    for path in sorted(updated.records):
        _check(path.casefold() not in folded, "colisão de nomes")
        folded.add(path.casefold())
        original = origins.get(path,path)
        text = files[path]
        if (original==path and project.files.get(path)==text and not link_note._MARK.search(text)
                and not any(set(v).intersection(origins) for v in links[path].values())):
            continue
        raw = tx._read(root,original)
        if original in project.files:
            _check(raw is not None and raw.decode("utf-8-sig")==project.files[original],
                   f"edição concorrente em {original}")
            tx._sources(project,[original],[])
        else:
            _check(raw is None and path.endswith("/__init__.py"),"destino inesperado")
        codec = "utf-8-sig" if raw and raw.startswith(BOM_UTF8) else "utf-8"
        data = text.encode(codec)
        if note_sync._eligible(path,text) and (link_note._MARK.search(text)
                                              or len(text.splitlines())<note_sync.WARNING-1):
            data = note_sync._transform(path,data,links[path],remove=False)
        if path in origins:
            _check(tx._read(root,path) is None, "destino ocupado")
        elif data==raw:
            continue
        _check(len(data)<=tx.MAX_FILE, "fonte acima do limite")
        before[path] = None if path in origins else raw
        after[path] = data
        files[path] = data.decode("utf-8-sig")
    # Publique as origens removidas por último. _commit guarda os bytes para reversão.
    for origin in moves:
        raw = tx._read(root,origin)
        _check(raw is not None and raw.decode("utf-8-sig")==project.files[origin],"origem alterada")
        before[origin],after[origin] = raw,None
    final = Project(root,snapshot=(files,[]),reuse=updated)
    _check(graph(final)==links,"anotações alteraram os imports")
    new_map = generate(final,final.overview(),tx.audit(final))
    if b"\r\n" in before[MAP]:
        new_map = new_map.replace(b"\n",b"\r\n")
    record["after"][MAP] = tx._stamp(new_map)
    record.pop("tests",None)
    after[MAP],after[tx.RECEIPT] = new_map,encoded(record)
    _check(len(after[MAP])<=tx.MAX_FILE and len(after[tx.RECEIPT])<=tx.MAX_RECORD,
           "mapa ou recibo excede o limite")
    return before,after,files


def _verify(root,checks,timeout=120):
    proof = evidence.validate(root,checks,prevent_bytecode=True,timeout=timeout)
    _check(proof and proof.get("suites"),"suíte sem evidência")
    return proof


def _execute(project,moves,changes,checks,baseline,timeout):
    root = project.root
    before,after,files = changes
    created = []
    def verify():
        _check(read(root)==(files,[]),"o índice mudou durante o movimento")
        proof = _verify(root,checks,timeout)
        _check(proof["suites"]==baseline["suites"],"o conjunto ou a contagem de testes mudou")
        _check(read(root)==(files,[]),"as fontes mudaram durante a validação")
        return proof
    # Crie somente pastas novas sob a mesma trava. Uma pasta de terceiros nunca é adotada.
    def prepare():
        for name in _directories(moves):
            folder = tx.safe(root,name)
            folder.mkdir()
            created.append(folder)
    try:
        return tx._apply(project,before,after,[],undo=False,prepare=prepare,validate=verify)
    except (Exception, KeyboardInterrupt):
        for folder in reversed(created):
            # Remova apenas diretórios vazios criados por este lote.
            try:
                folder.rmdir()
            except OSError:
                pass
        raise


def run(project, checks, *, apply=False, baseline=None, changed=None, timeout=120):
    if project.skipped:
        return {"status":"partial"}
    if not checks or project.missing:
        return {"status":"unchanged"}
    tests = set()
    for check in checks:
        if check["kind"]=="tests":
            tests.update(folders.selected_tests(project,check["argv"]))
    rejected = 0
    for moves in folders.proposals(project,tests,changed):
        try:
            plan = _plan(project,moves,tests)
        except (ValueError, OSError, SyntaxError, RecursionError):
            rejected += 1
            continue
        result = dict(status="planned", moves=moves, imports="verified")
        if not apply:
            return result
        if baseline is None:
            baseline = _verify(project.root,checks)
        _check(baseline["fingerprint"]==evidence._fingerprint(project.root,project.files),
               "a suíte inicial usou outra versão do projeto")
        proof = _execute(project,moves,plan,checks,baseline,timeout)
        result.update(status="applied",tests=evidence._public(proof))
        return result
    return {"status":"unchanged", "skipped_groups":rejected}


def automatic(root, command, initial, timeout=120):
    """Reutilize só o comando explícito e aprovado neste teste. Nunca execute testes em hooks."""
    suite = initial.get("tests",{})
    if (initial.get("status")!="aprovado" or suite.get("status")!="aprovado"
            or not (root/tx.RECEIPT).is_file()):
        return {}
    try:
        state,_ = note_sync._stamp(root,remove=False)
        if state!="ready":
            return {}
        project = Project(root,persist=True)
        checks=[dict(kind="tests",argv=list(command))]
        if suite.get("command_sha256")!=evidence.command_sha256(command):
            return {}
        result = run(project,checks,apply=True,timeout=timeout,baseline={**suite,"fingerprint":initial["fingerprint"]})
        return result if result["status"]=="applied" else {}
    except tx.IntegrationError as exc:
        return dict(status=exc.status,verification=exc.verification)
    except (ValueError, OSError, SyntaxError, KeyError, TypeError, RecursionError):
        return {}


def report(args):
    project = Project(args.root,persist=False)
    checks = validation.discover(project)
    if args.verify:
        _check(validation.runner(args.verify),"use um executor de testes reconhecido")
        checks=[dict(kind="tests",argv=args.verify)]
    selected = scope(project.root,args.base,False)[0] if args.changed else None
    try:
        result=run(project,checks,apply=args.apply,changed=selected)
    except tx.IntegrationError as exc:
        result=dict(status=exc.status,verification=exc.verification)
    print(json.dumps(result,ensure_ascii=True,separators=(",",":")))
    return 0 if result["status"] in {"applied","planned","unchanged"} else 2
