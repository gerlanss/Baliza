"""Opt-in portable mode. A static reference does not certify architecture."""
from hashlib import sha256
import json
import os

from . import __version__, limits, responsibilities, review, flow, advice, evidence
from .git_scope import before_many, git, scope
from .portable import Project, _aliases, _resolve, imports
from .evidence import EVIDENCE


NOTICE = "Partial static analysis. Python boundaries and test coverage are not validated."
GROUPS = dict(symbols="Symbols", contracts="Related contracts", relations="Cross-file evidence", consumers="Consumers",
              dependencies="Dependencies", tests="References in test files", imports="Local imports",
              routes="Routes", missing="Local imports to check", changed="Changes",
              limits="Files at warning or above line limit", organization="Organization",
              sources="Reuse points", scenarios="Test scenarios", decisions="Architecture decisions")


def _fingerprint(files):
    digest = sha256(__version__.encode())
    for path in sorted(files):
        digest.update(path.encode("utf-8") + b"\0" + sha256(files[path].encode("utf-8")).digest())
    return digest.hexdigest()


def _command(root, args):
    if len(args.command)<2 or args.command[0]!="--":
        raise ValueError("provide test --run -- <executable> <arguments> for a trusted project")
    command=args.command[1:]
    from .note_sync import automatic
    automatic(root)
    if args.reuse:
        last=evidence.status(Project(root,persist=False))
        if last["status"]=="aprovado" and last["command_sha256"]==evidence.command_sha256(command):
            print(json.dumps(dict(last,tests=last,reused=True),ensure_ascii=True))
            return 0
    result=evidence.run(root,command,args.timeout,quiet=True)
    from .organize import automatic as group
    if change:=group(root,command,result,args.timeout):
        result["organization"]=change
        if change.get("tests"):
            result.update(tests=change["tests"],fingerprint=evidence._fingerprint(root,Project(root,persist=False).files))
        elif change["status"]!="rolled_back":
            result.update(status="nao_verificado",reason="codigo_mudou")
    print(json.dumps(result, ensure_ascii=True))
    return {"aprovado":0,"falhou":1,"nao_verificado":2}[result["status"]]


def _changes(project, base):
    if not (project.root/".git").exists():
        raise ValueError("comparison requires a separate Git root. Without Git, use maintain or --portable check --all")
    changed, ref = scope(project.root, base, False)
    return set(project.records).intersection(changed), ref


def _check(project, args):
    if args.performance or args.protections or args.concentration:
        raise ValueError("specialized Python diagnostics require contract mode")
    paths, ref = (set(project.records), None) if args.all else _changes(project, args.base)
    touched = paths.copy()
    pressure = limits.audit(project, paths=paths)
    missing = project.missing
    wanted = {row["path"] for row in pressure}
    if ref and missing:
        # An unedited file also loses an import when its target is moved.
        old_paths = {os.fsdecode(p) for p in git(project.root,"ls-tree","-rz","--name-only",ref).split(b"\0") if p}
        configs = {"tsconfig.json","jsconfig.json"}
        wanted.update(({r["path"] for r in missing} | configs) & old_paths)
    old = before_many(project.root,ref,wanted) if ref and wanted else {}
    rows = list(limits.findings(pressure, old, editing=args.editing))
    if ref and missing:
        old_aliases = _aliases({p:v.decode("utf-8-sig",errors="replace") for p,v in old.items()
                                if v is not None and p in configs})
    for row in missing:
        path = row["path"]
        if old.get(path) is not None:
            text = old[path].decode("utf-8-sig", errors="replace")
            if (any(item["source"]==row["name"] for item in imports(text))
                    and not _resolve(old_paths,old_aliases,path,row["name"])[0]):
                continue
        paths.add(path)
        rows.append(dict(severity="aviso",rule="import_local",path=path,
                         note=f"Line {row['line']}: check the destination of {row['name']}."))
    if args.require_boundaries:
        rows.append(dict(severity="erro",rule="fronteiras_nao_declaradas",path="architecture.json",
                         note="Portable mode does not certify module boundaries."))
    partial = False
    if not args.test_status:
        if args.all:
            items = review.audit(project)
        else:
            items, partial = review.changed(project, touched, ref, editing=args.editing)
        rows.extend(review.hints(items))
    ok = not any(r["severity"]=="erro" for r in rows)
    coverage = dict(mode="sem_fronteiras", source_scope="entire_project" if args.all else "changed_files",
                    analyzed_files=sorted(paths), behavior_coverage="nao_medida", skipped=project.skipped)
    if partial:
        coverage["organization_partial"] = True
    data = dict(ok=ok, checker_version=__version__, status="sem_fronteiras" if ok else "violacao",
                coverage=coverage, note=NOTICE, findings=rows)
    if args.test_status:
        # An explicit process may be only a typecheck. Never promote it to verified tests.
        data["command"] = evidence.last_command(project)
        data["tests"] = evidence.status(project)
        if ok and ref and data["tests"]["status"]=="aprovado":
            data["suggestions"] = advice.finish(project,touched,ref)
    if args.format=="text":
        print(NOTICE)
        if project.skipped:
            print(f"Skipped files · {len(project.skipped)}")
        if partial:
            print("Organization comparison is incomplete. See review.")
        for row in rows:
            print(row["severity"], row["path"], row["note"])
        if args.test_status:
            print("Last explicit command ·", data["command"]["status"])
            print("Tests ·", data["tests"]["status"])
    else:
        print(json.dumps(data, ensure_ascii=True))
    return 0 if ok else 1


def _render(data):
    lines = []
    if "languages" in data:
        lines.append(f"{data['files']} files · {data['symbols']} symbols · {data['contracts']} .sema links")
        lines.append(", ".join(f"{name} ({n})" for name,n in data["languages"].items()))
        if data["frameworks"]:
            lines.append("Technologies · " + ", ".join(f["name"] for f in data["frameworks"]))
    else:
        target = data["target"]
        label = f":{target['line']} · {target['name']}" if target else ""
        lines.append(f"{data['path']}{label} · {data['language']}")
        if "responsibility" in data:
            lines.append(data["responsibility"]["summary"])
        if "excerpt" in data:
            lines.append("  " + data["excerpt"])
    for key, title in GROUPS.items():
        if key not in data["totals"] or not data[key]:
            continue
        lines.append(f"{title} · {len(data[key])} of {data['totals'][key]}")
        for item in data[key]:
            if key == "decisions":
                lines.append(f"  {item['path']} · {item['status']} · {item['title']} · {item['why']}")
                continue
            if key == "relations":
                lines.append(f"  {item['kind']} {item['name']} · {item['source']}:{item['line']} "
                             f"→ {item['target']}:{item['target_line']} ({item['confidence']})")
                continue
            if key == "limits":
                lines.append(f"  {item['path']} · {limits.describe(item)}")
                continue
            if key == "organization" and "score" in item:
                from .project_map import _finding_note
                lines.append(f"  {item['path']}:{item['line']} · {_finding_note(item, 'en')} · "
                             f"Priority {item['score']} · " + ", ".join(item["reasons"][:3]))
                continue
            if key in {"organization","sources","scenarios"}:
                lines.append(f"  {item['path']}:{item['line']} · {item['note']}")
                continue
            location = item.get("path", data.get("path", ""))
            name = item.get("name") or f"{item.get('method','')} {item.get('route','')}"
            lines.append(f"  {location}:{item['line']} · {name}")
    if data["skipped"]:
        lines.append(f"Skipped files · {len(data['skipped'])}")
    if data.get("organization_partial"):
        lines.append("Organization comparison is incomplete. See review.")
    lines.append(data["note"])
    return "\n".join(lines)


def run(args):
    root = args.root.resolve()
    if args.cmd=="test":
        return _command(root, args)
    if args.cmd not in {"scan","explain","impact","health","check"}:
        raise ValueError("command available only in Python contract mode")
    limit = getattr(args,"limit",5)
    if limit<1:
        raise ValueError("limit must be positive")
    project = Project(root, persist=args.cmd!="check" or args.editing and not args.test_status)
    if args.cmd=="check":
        return _check(project,args)
    query = args.cmd in {"explain","impact"}
    if query:
        data = project.query(args.file, args.symbol, args.line, relation_limit=None)
        if not data["target"] or args.full:
            data["responsibility"] = responsibilities.describe(project, args.file, language="en")
        if args.cmd == "impact":
            from .decisions import relevant
            if recorded := relevant(project, {args.file}):
                data["decisions"] = recorded
            sources = flow.sources(project, review.audit(project), path=args.file, target=data["target"])
            if sources:
                data["sources"] = [r for r in sources if args.full or r["confidence"]=="high"]
            related = [g for g in advice.groups(project,{args.file}) if g["gaps"] and
                       (not data["target"] or (g["name"]==data["target"]["name"] and g["path"]==args.file))]
            if related:
                data["scenarios"] = related
            associated = list(review.focused(project, args.file, data["target"], full=args.full))
            if associated:
                data["organization"] = associated
        if args.cmd=="explain" and data["target"]:
            number = args.line or data["target"]["line"]
            data["excerpt"] = project.files[args.file].splitlines()[number-1].strip()[:220]
        unique = {}
        for row in data["dependencies"]:
            unique.setdefault((row["path"],row["line"],row["name"]),row)
        data["dependencies"] = list(unique.values())
    else:
        data = project.overview()
        if args.cmd=="health":
            paths = set(project.records)
            if args.changed:
                paths, data["revision"] = _changes(project,args.base)
                data["changed"] = [dict(path=p,line=1,name=f"{len(project.incoming[p])} chamadas candidatas")
                                   for p in sorted(paths)]
                data["routes"] = [row for row in data["routes"] if row["path"] in paths]
                data["organization"], data["organization_partial"] = review.changed(project, paths, data["revision"])
            else:
                data["organization"] = review.audit(project)
            data["missing"] = [row for row in project.missing if row["path"] in paths]
            data["limits"] = limits.audit(project, paths=paths)
            if args.tests:
                data["scenarios"] = advice.groups(project,paths)
                for name in ("limits","missing","organization","routes"):
                    data.pop(name,None)
    data.update(note=NOTICE, totals={}, mode="portable")
    for key in GROUPS:
        if isinstance(data.get(key), list):
            data["totals"][key] = len(data[key])
            if key == "organization" and args.cmd == "health":
                from .risk import rank
                data[key] = rank(project, data[key], limit=limit)
            if not getattr(args,"full",False):
                cap = min(2,limit) if query and key in {"sources","scenarios","decisions"} else limit
                data[key] = data[key][:cap]
    if args.format=="json":
        print(json.dumps(data,ensure_ascii=True,indent=2))
    else:
        message = _render(data)
        if query and not args.full:
            from .memory import delta
            message = delta(project.man, args, message)
        if message:
            print(message)
    return 0
