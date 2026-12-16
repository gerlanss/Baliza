"""Test suggestions and local dismissals. Never dismiss failures or required checks."""
import json
import os
import re
from hashlib import sha256

from .git_scope import scope
from .manifest import confined
from .portable import Project
from .test_gate import read_small, write_local_json

FILE = ".baliza/dismissed.json"
KEY = re.compile(r"[0-9a-f]{64}\Z")
_STOCK_LABELS = {"zerar saldo via ajuste": "adjust stock to zero",
                 "vender a última unidade": "sell the last unit"}


def _id(*parts):
    return sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def groups(project,paths=None):
    from .scenarios import audit
    out=[]
    for item in audit(project,paths):
        missing = tuple(c["name"] for c in item["scenarios"] if c["status"]=="missing")
        out.append(dict(item,key=_id(item["key"],missing,item["confidence"])))
    return sorted(out,key=lambda r:(not r["gaps"],r.get("kind")!="stock",-r["gaps"],r["path"],r["line"]))


def validation(project,paths,ref):
    """A strong hypothesis about a new boundary, only at completion."""
    from .review import baseline
    if not paths or project.skipped or not ref:
        return []
    current=groups(project,paths)
    rows = [r for r in current if r["gaps"] and r["confidence"]=="high"]
    if not rows:
        return []
    _, prior = baseline(project,paths,ref)
    if prior is False:
        return []
    from .scenarios import untested
    unmeasured = {(r["path"],r["name"]) for r in untested(prior)} if prior else set()
    known = {(r["path"],r["name"],s["name"]) for r in groups(prior) for s in r["scenarios"]
             if s["status"]!="observed"} if prior else set()
    result=[]
    stock_groups={}
    for r in rows:
        if r.get("kind")!="stock" and (r["path"],r["name"]) in unmeasured:
            continue
        gaps=[s["name"] for s in r["scenarios"] if s["status"]=="missing" and
              (r["path"],r["name"],s["name"]) not in known]
        if gaps:
            if r.get("kind")=="stock":
                # One suggestion per file, keeping adjustment and sale distinct.
                first,items=stock_groups.setdefault(r["path"],(r,[]))
                items.extend(g for g in gaps if g not in items)
                continue
            note=f"{r['name']} · no identified test for " + " and ".join(gaps[:2]) + "."
            result.append(dict(path=r["path"],line=r["line"],rule="lacuna_teste",severity="aviso",
                               category="validation",key=r["key"],note=note))
    # Dynamic inputs remain visible in scenarios without expanding automatic warnings.
    boundaries=[dict(path=r["path"],line=r["line"],rule="lacuna_teste",severity="aviso",
                     category="validation",key=r["key"],
                     note="Check " + " and ".join(_STOCK_LABELS.get(item, item) for item in items[:2]) +
                     ". Verify success, zero balance, and rejection without changing the balance.")
                for r,items in stock_groups.values()]
    return (boundaries+result)[:16]


def finish(project, paths, ref):
    """One suggestion at a time. Never let documentation hide a test."""
    gaps = validation(project, paths, ref)
    if gaps:
        return gaps
    from .maintenance import suggestion
    try:
        return suggestion(project, paths, ref)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return []


def integrated_validation(root, paths, ref):
    """Optional suggestions do not affect Python contract results."""
    from .preference import state
    try:
        if ref and (root/".baliza/integration/last.json").is_file() and state(root)["status"]=="yes":
            return finish(Project(root,persist=False),paths,ref)
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        pass
    return []


def report(args):
    from .scenarios import untested
    if args.limit<1:
        raise ValueError("the limit must be positive")
    project=Project(args.root,persist=False)
    if args.file and args.file not in project.records:
        raise ValueError("file is outside the index")
    selected=ref=None
    if args.changed:
        if not (project.root/".git").exists():
            raise ValueError("comparison requires a Git root")
        selected,ref=scope(project.root,args.base,False)
    rows=[r for r in groups(project,selected) if (not args.file or r["path"]==args.file)
          and (not args.symbol or r["name"]==args.symbol)]
    absent=[r for r in untested(project,selected) if (not args.file or r["path"]==args.file)
            and (not args.symbol or r["name"]==args.symbol)]
    data=dict(mode="static",partial=bool(project.skipped),base=ref,total=len(rows),
              without_tests=absent[:args.limit],total_without_tests=len(absent),
              missing=sum(r["gaps"] for r in rows),groups=rows[:args.limit])
    if args.format=="text":
        print(f"{len(rows)} groups with static evidence · {data['missing']} scenarios without an identified test")
        for r in data["without_tests"]:
            print(f"{r['path']}:{r['line']} · {r['name']} has no associated test")
        for r in data["groups"]:
            print(f"{r['path']}:{r['line']} · {r['name']}")
            for s in r["scenarios"]:
                state={"missing":"no example","unknown":"uncertain","observed":"observed"}[s["status"]]
                print(f"  {state} · {_STOCK_LABELS.get(s['name'], s['name'])}")
        if data["partial"]:
            print("Partial read.")
    else:
        print(json.dumps(data,ensure_ascii=True,separators=(",",":")))
    return 0


def _memory(root):
    path=confined(root,FILE)
    try:
        data=read_small(path,96*1024)
    except FileNotFoundError:
        data={}
    if (not isinstance(data,dict) or len(data)>8 or any(not KEY.fullmatch(k)
        or not isinstance(v,list) or len(v)>128 or any(not isinstance(x,str) or not KEY.fullmatch(x)
        for x in v) for k,v in data.items())):
        raise ValueError("invalid suggestion memory")
    return path,data


def allowed(root,ref,session,rows):
    if not session:
        return rows
    try:
        _,data=_memory(root)
        ignored=set(data.get(_id(ref,session),()))
    except (OSError,ValueError,TypeError,RecursionError):
        return rows
    return [r for r in rows if r.get("severity")!="aviso" or r.get("category") not in {"organization","validation"}
            or r.get("key") not in ignored]


def dismiss(args):
    root=args.root.resolve()
    session=args.session or os.getenv("BALIZA_SESSION") or os.getenv("CODEX_THREAD_ID")
    if not session or not KEY.fullmatch(args.key):
        raise ValueError("provide --session and the review or scenarios key")
    if not (root/".git").exists():
        raise ValueError("session memory requires a Git base")
    base=args.base
    if not base and (root/".baliza/install.json").is_file():
        from .install import read_state
        base=read_state(root)["baseline"]
    paths,ref=scope(root,base or "HEAD",False)
    if not args.undo:
        from .review import audit
        project=Project(root,persist=False)
        from .maintenance import collect, _ref_key, outdated_notes
        from .note_refs import stale
        if (not any(r["key"]==args.key for r in [*audit(project),*groups(project)])
                and not any(row.get("key")==args.key for _,row in collect(project))
                and not any(_ref_key(r)==args.key for r in stale(project))
                and not any(_ref_key(r)==args.key for r in outdated_notes(project,paths,ref))):
            raise ValueError("the evidence is no longer present")
    file,data=_memory(root)
    key=_id(ref,session)
    values=[k for k in data.pop(key,[]) if k!=args.key]
    if not args.undo:
        values.append(args.key)
    if values:
        data[key]=values[-128:]
    file.parent.mkdir(exist_ok=True)
    write_local_json(file,dict(list(data.items())[-8:]))
    print(json.dumps(dict(status="restored" if args.undo else "dismissed")))
    return 0
