"""Plan a structural change and validate it within the integration transaction."""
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
    """Recompute both ends of references. Do not accept a lost edge."""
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
           "the move would exceed the index limit")
    updated = Project(project.root,snapshot=(files,[]),reuse=project)
    _check(not updated.missing, "unresolved local import")
    links = graph(updated)
    for old, row in graph(project).items():
        new = moves.get(old,old)
        wanted = sorted(moves.get(p,p) for p in row["imports"])
        _check(links[new]["imports"]==wanted, f"dependencies differ in {old}")
    return updated,links


def _plan(project, moves, protected):
    root = project.root
    state, guards = note_sync._stamp(root,remove=False)
    _check(state=="ready", "organization requires an intact and accepted integration")
    record = map_sync._validated_record(root,guards[tx.RECEIPT],guards[MAP])
    language = "en" if record.get("documentation") == "1.0.0-en" else "pt"
    _check(not set(record["before"]).intersection(moves),
           "source is needed to undo a previous extraction or annotation")
    _check(not protected.intersection(moves), "a protected entry would be moved")
    if next(iter(moves)).endswith(".py"):
        _check(guards["architecture.json"] is None, "a module contract is declared")
    for folder in _directories(moves):
        _check(not tx.safe(root,folder).exists(), f"destination folder already exists: {folder}")
    updated, links = _rewritten(project,moves)
    before, after = guards.copy(), guards.copy()
    origins = {new:old for old,new in moves.items()}
    files = updated.files.copy()
    folded = set()
    for path in sorted(updated.records):
        _check(path.casefold() not in folded, "name collision")
        folded.add(path.casefold())
        original = origins.get(path,path)
        text = files[path]
        if (original==path and project.files.get(path)==text and not link_note._MARK.search(text)
                and not any(set(v).intersection(origins) for v in links[path].values())):
            continue
        raw = tx._read(root,original)
        if original in project.files:
            _check(raw is not None and raw.decode("utf-8-sig")==project.files[original],
                   f"concurrent edit in {original}")
            tx._sources(project,[original],[])
        else:
            _check(raw is None and path.endswith("/__init__.py"),"unexpected destination")
        codec = "utf-8-sig" if raw and raw.startswith(BOM_UTF8) else "utf-8"
        data = text.encode(codec)
        if note_sync._eligible(path,text) and (link_note._MARK.search(text)
                                              or len(text.splitlines())<note_sync.WARNING-1):
            data = note_sync._transform(path,data,links[path],remove=False,language=language)
        if path in origins:
            _check(tx._read(root,path) is None, "destination already occupied")
        elif data==raw:
            continue
        _check(len(data)<=tx.MAX_FILE, "source exceeds the size limit")
        before[path] = None if path in origins else raw
        after[path] = data
        files[path] = data.decode("utf-8-sig")
    # Publish removed origins last. _commit saves the bytes for rollback.
    for origin in moves:
        raw = tx._read(root,origin)
        _check(raw is not None and raw.decode("utf-8-sig")==project.files[origin],"source changed")
        before[origin],after[origin] = raw,None
    final = Project(root,snapshot=(files,[]),reuse=updated)
    _check(graph(final)==links,"annotations changed the imports")
    new_map = generate(final,final.overview(),tx.audit(final),language=language)
    if b"\r\n" in before[MAP]:
        new_map = new_map.replace(b"\n",b"\r\n")
    record["after"][MAP] = tx._stamp(new_map)
    map_sync.remember_inputs(record, final, language)
    record.pop("tests",None)
    after[MAP],after[tx.RECEIPT] = new_map,encoded(record)
    _check(len(after[MAP])<=tx.MAX_FILE and len(after[tx.RECEIPT])<=tx.MAX_RECORD,
           "map or receipt exceeds the size limit")
    return before,after,files


def _verify(root,checks,timeout=120):
    proof = evidence.validate(root,checks,prevent_bytecode=True,timeout=timeout)
    _check(proof and proof.get("suites"),"test suite has no evidence")
    return proof


def _execute(project,moves,changes,checks,baseline,timeout):
    root = project.root
    before,after,files = changes
    created = []
    def verify():
        _check(read(root)==(files,[]),"the index changed during the move")
        proof = _verify(root,checks,timeout)
        _check(proof["suites"]==baseline["suites"],"the test suites or counts changed")
        _check(read(root)==(files,[]),"the sources changed during validation")
        return proof
    # Create only new folders under the same lock. Never adopt another party's folder.
    def prepare():
        for name in _directories(moves):
            folder = tx.safe(root,name)
            folder.mkdir()
            created.append(folder)
    try:
        return tx._apply(project,before,after,[],undo=False,prepare=prepare,validate=verify)
    except (Exception, KeyboardInterrupt):
        for folder in reversed(created):
            # Remove only empty directories created by this batch.
            try:
                folder.rmdir()
            except OSError:
                pass
        raise


def _protected_paths(project, tests):
    # Import rewrites do not migrate script arguments, Sema references or
    # the files named by an architectural decision.
    from . import decisions, relations
    records, partial = decisions.records(project)
    _check(not partial, "decision references could not be verified")
    protected = set(tests)
    for ref in relations.edges(project):
        if ref["kind"] == "process":
            protected.add(ref["target"])
        elif ref["kind"] == "contract":
            protected.add(ref["source"])
    for decision in records:
        if decision["status"] != "superseded":
            protected.update(decision["files"])
    return protected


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
    protected = None
    for moves in folders.proposals(project,tests,changed):
        try:
            if protected is None:
                protected = _protected_paths(project, tests)
            plan = _plan(project,moves,protected)
        except (ValueError, OSError, SyntaxError, RecursionError):
            rejected += 1
            continue
        result = dict(status="planned", moves=moves, imports="verified")
        if not apply:
            return result
        if baseline is None:
            baseline = _verify(project.root,checks)
        _check(baseline["fingerprint"]==evidence._fingerprint(project.root,project.files),
               "the initial suite used a different project version")
        proof = _execute(project,moves,plan,checks,baseline,timeout)
        result.update(status="applied",tests=evidence._public(proof))
        return result
    return {"status":"unchanged", "skipped_groups":rejected}


def automatic(root, command, initial, timeout=120):
    """Reuse only the explicit command approved for this test. Never run tests in hooks."""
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
        _check(validation.runner(args.verify),"use a recognized test runner")
        checks=[dict(kind="tests",argv=args.verify)]
    selected = scope(project.root,args.base,False)[0] if args.changed else None
    try:
        result=run(project,checks,apply=args.apply,changed=selected)
    except tx.IntegrationError as exc:
        result=dict(status=exc.status,verification=exc.verification)
    print(json.dumps(result,ensure_ascii=True,separators=(",",":")))
    return 0 if result["status"] in {"applied","planned","unchanged"} else 2
