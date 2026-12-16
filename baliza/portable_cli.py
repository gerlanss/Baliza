"""Modo portátil opt-in. Uma referência estática não certifica a arquitetura."""
from hashlib import sha256
import json
import os

from . import __version__, limits, responsibilities, review, flow, advice, evidence
from .git_scope import before_many, git, scope
from .portable import Project, _aliases, _resolve, imports
from .evidence import EVIDENCE


NOTICE = "Análise estática parcial. Sem validação das fronteiras Python ou medição de cobertura."
GROUPS = dict(symbols="Símbolos", contracts="Contratos relacionados", consumers="Consumidores",
              dependencies="Dependências", tests="Referências em arquivos de teste", imports="Imports locais",
              routes="Rotas", missing="Imports locais a conferir", changed="Alterações",
              limits="Arquivos no aviso ou acima do teto de linhas", organization="Organização",
              sources="Pontos de reuso", scenarios="Cenários de teste")


def _fingerprint(files):
    digest = sha256(__version__.encode())
    for path in sorted(files):
        digest.update(path.encode("utf-8") + b"\0" + sha256(files[path].encode("utf-8")).digest())
    return digest.hexdigest()


def _command(root, args):
    if len(args.command)<2 or args.command[0]!="--":
        raise ValueError("informe test --run -- <executável> <argumentos> para um projeto confiável")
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
        raise ValueError("a comparação exige uma raiz Git própria. Sem Git, use maintain ou --portable check --all")
    changed, ref = scope(project.root, base, False)
    return set(project.records).intersection(changed), ref


def _check(project, args):
    if args.performance or args.protections or args.concentration:
        raise ValueError("os diagnósticos especializados de Python exigem o modo de contratos")
    paths, ref = (set(project.records), None) if args.all else _changes(project, args.base)
    touched = paths.copy()
    pressure = limits.audit(project, paths=paths)
    missing = project.missing
    wanted = {row["path"] for row in pressure}
    if ref and missing:
        # Um arquivo não editado também perde um import quando seu destino é movido.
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
                         note=f"Linha {row['line']}: confira o destino de {row['name']}."))
    if args.require_boundaries:
        rows.append(dict(severity="erro",rule="fronteiras_nao_declaradas",path="architecture.json",
                         note="O modo portátil não certifica fronteiras entre módulos."))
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
        # O processo explícito pode ter sido só um typecheck. Nunca promova isso a suíte comprovada.
        data["command"] = evidence.last_command(project)
        data["tests"] = evidence.status(project)
        if ok and ref and data["tests"]["status"]=="aprovado":
            data["suggestions"] = advice.finish(project,touched,ref)
    if args.format=="text":
        print(NOTICE)
        if project.skipped:
            print(f"Arquivos omitidos · {len(project.skipped)}")
        if partial:
            print("Comparação de organização incompleta. Consulte review.")
        for row in rows:
            print(row["severity"], row["path"], row["note"])
        if args.test_status:
            print("Último comando explícito ·", data["command"]["status"])
            print("Testes ·", data["tests"]["status"])
    else:
        print(json.dumps(data, ensure_ascii=True))
    return 0 if ok else 1


def _render(data):
    lines = []
    if "languages" in data:
        lines.append(f"{data['files']} arquivos · {data['symbols']} símbolos · {data['contracts']} vínculos .sema")
        lines.append(", ".join(f"{name} ({n})" for name,n in data["languages"].items()))
        if data["frameworks"]:
            lines.append("Tecnologias · " + ", ".join(f["name"] for f in data["frameworks"]))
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
        lines.append(f"{title} · {len(data[key])} de {data['totals'][key]}")
        for item in data[key]:
            if key == "limits":
                lines.append(f"  {item['path']} · {limits.describe(item)}")
                continue
            if key in {"organization","sources","scenarios"}:
                lines.append(f"  {item['path']}:{item['line']} · {item['note']}")
                continue
            location = item.get("path", data.get("path", ""))
            name = item.get("name") or f"{item.get('method','')} {item.get('route','')}"
            lines.append(f"  {location}:{item['line']} · {name}")
    if data["skipped"]:
        lines.append(f"Arquivos omitidos · {len(data['skipped'])}")
    if data.get("organization_partial"):
        lines.append("Comparação de organização incompleta. Consulte review.")
    lines.append(data["note"])
    return "\n".join(lines)


def run(args):
    root = args.root.resolve()
    if args.cmd=="test":
        return _command(root, args)
    if args.cmd not in {"scan","explain","impact","health","check"}:
        raise ValueError("comando exclusivo do modo de contratos Python")
    limit = getattr(args,"limit",5)
    if limit<1:
        raise ValueError("o limite precisa ser positivo")
    project = Project(root, persist=args.cmd!="check" or args.editing and not args.test_status)
    if args.cmd=="check":
        return _check(project,args)
    query = args.cmd in {"explain","impact"}
    if query:
        data = project.query(args.file, args.symbol, args.line)
        if not data["target"] or args.full:
            data["responsibility"] = responsibilities.describe(project, args.file)
        if args.cmd == "impact":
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
            if not getattr(args,"full",False):
                cap = min(2,limit) if query and key in {"sources","scenarios"} else limit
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
