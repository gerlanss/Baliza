"""Compare evidências individuais. Reduzir um indicador não cancela uma regressão em outro."""
import json

from . import limits, review, scenarios
from .git_scope import scope
from .portable import Project

LABELS = dict(duplicates="Duplicações",complexity="Funções complexas",cycles="Grupos cíclicos",
              coupling="Acoplamento alto",responsibilities="Responsabilidades",
              untested="Regras sem teste associado",gaps="Cenários sem exemplo em funções testadas",
              oversize="Arquivos acima do teto",dense="Fontes compactadas")
KINDS = {"complexidade":"complexity", "ciclo":"cycles", "acoplamento":"coupling", "codigo_compactado":"dense",
         "grupos_independentes":"responsibilities", "responsabilidades_concentradas":"responsibilities",
         "persistencia_na_interface":"responsibilities"}


def measures(project):
    values = {name:{} for name in LABELS}
    if project is None:
        return values
    for item in review.audit(project):
        metrics = item.get("metrics",{})
        scores = tuple(metrics.get(k,0) for k in ("complexity","depth","size"))
        kind = KINDS.get(item["rule"],"duplicates")
        values[kind][item["key"]] = (scores, item)
    for row in limits.audit(project):
        if row["level"] == "error":
            values["oversize"][row["path"]] = ((row["lines"],),dict(row,rule="teto_linhas",line=1))
    for item in scenarios.untested(project):
        values["untested"][item["path"],item["name"]] = ((1,),dict(item,rule="sem_teste",note=item["name"]))
    for group in scenarios.audit(project):
        for case in group["scenarios"]:
            if case["status"]=="missing":
                identity = (group["path"],group["name"],case["name"])
                values["gaps"][identity] = ((1,),dict(path=group["path"],line=group["line"],
                    name=group["name"],rule="lacuna",note=case["name"]))
    return values


def compare(project, previous, *, limit=5):
    then, now = measures(previous), measures(project)
    metrics, issues, resolved = {}, [], []
    for name in LABELS:
        old, new = then[name], now[name]
        opened = set(new)-set(old)
        closed = set(old)-set(new)
        # Os exemplos de uma função passam a ser observáveis após o primeiro teste.
        # Não contabilize a primeira medição como regressão, nem sua perda como melhoria.
        newly_observable = set()
        lost_measurement = set()
        if name=="gaps":
            newly_observable = {key for key in opened if key[:2] in then["untested"]}
            lost_measurement = {key for key in closed if key[:2] in now["untested"]}
            opened -= newly_observable
            closed -= lost_measurement
        worse = set()
        better = set()
        for k in old.keys() & new.keys():
            diffs = [a-b for a,b in zip(new[k][0],old[k][0])]
            if max(diffs)>0:
                worse.add(k)
            elif min(diffs)<0:
                better.add(k)
        metrics[name] = dict(before=len(old),after=len(new),delta=len(new)-len(old),
                             opened=len(opened),resolved=len(closed),worsened=len(worse),improved=len(better))
        if name=="gaps":
            metrics[name].update(newly_observable=len(newly_observable),no_longer_observable=len(lost_measurement))
        for dest,keys,items in ((issues,opened|worse,new),(resolved,closed|better,old)):
            for k in keys:
                dest.append(dict(category=name,**items[k][1]))
    def order(row):
        return (row.get("confidence")!="high",row["path"],row["line"],row["rule"],row.get("note",""))
    return dict(metrics=metrics,regressions=len(issues),improvements=len(resolved),
                findings=sorted(issues,key=order)[:limit],resolved=sorted(resolved,key=order)[:limit])


def report(args):
    if args.limit<1:
        raise ValueError("o limite precisa ser positivo")
    root = args.root.resolve()
    if not (root/".git").exists():
        raise ValueError("a comparação de dívida requer uma raiz Git")
    paths, ref = scope(root,args.base,False)
    project = Project(root,persist=False)
    _, previous = review.baseline(project,paths,ref)
    result = dict(base=ref,partial=previous is False)
    if previous is not False:
        result.update(compare(project, previous, limit=args.limit))
    if args.format=="text":
        if result["partial"]:
            print("Histórico incompleto. A comparação ficou indisponível.")
        else:
            for name, row in result["metrics"].items():
                print(f"{LABELS[name]} · {row['before']} → {row['after']} · "
                      f"{row['opened']+row['worsened']} novos ou agravados")
            for row in result["findings"]:
                print(f"{row['path']}:{row['line']} · {row.get('note',row['rule'])}")
    else:
        print(json.dumps(result, ensure_ascii=True, separators=(",",":")))
    return 0
