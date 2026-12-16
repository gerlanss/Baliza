"""Custos locais de decisão, chamadas e componentes cíclicos. Sem executar as fontes."""
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import PurePosixPath

from .languages import LANGUAGES, _tokens
from .portable import _TEST


def _python(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    blocks = (ast.If, ast.IfExp, ast.While, ast.For, ast.AsyncFor, ast.ExceptHandler, ast.match_case)
    for fn in ast.walk(tree):
        if not isinstance(fn, functions):
            continue
        work = [(child, 0) for child in fn.body]
        cc, depth = 1, 0
        while work:
            node, level = work.pop()
            if isinstance(node, functions + (ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(node, blocks):
                level += 1
                depth = max(level, depth)
                cc += 1
            if isinstance(node, ast.BoolOp):
                cc += len(node.values) - 1
            work.extend((child, level) for child in ast.iter_child_nodes(node))
        yield dict(name=fn.name, line=fn.lineno, end=fn.end_lineno, complexity=cc, depth=depth)


def _braces(lang, text, record):
    # Medida lexical, sem tratar objetos literais ou blocos de classe como decisões.
    functions = [s for s in record["symbols"] if s["kind"] in {"function","method","component"}]
    if not functions:
        return
    tokens = list(_tokens(text, lang, 1))
    if len(tokens)>50000:
        return
    from bisect import bisect_left
    lines = [line for _,line in tokens]
    budget = 100000
    for fn in functions:
        start, end = fn["line"], fn["end"]
        i, stop = bisect_left(lines,start), bisect_left(lines,end+1)
        budget -= stop-i
        if budget<0:
            break
        blocks, cc, depth, level, pending = [], 1, 0, 0, False
        while i < stop:
            word = tokens[i][0]
            nxt = tokens[i+1][0] if i+1<stop else ""
            if word in {"if","for","while","catch","case"}:
                cc += 1
                pending = word!="case"
            elif (word in {"&","|","?"} and nxt==word):
                cc += 1
                i += 1
            elif word=="?" and nxt not in {":", ".", ",", ")"}:
                cc += 1
            elif word=="{":
                blocks.append(pending)
                level += int(pending)
                depth = max(level,depth)
                pending = False
            elif word=="}" and blocks:
                level -= int(blocks.pop())
                pending = False
            elif word==";":
                pending = False
            i += 1
        yield dict(name=fn["name"],line=start,end=end,complexity=cc,depth=depth)


def facts(path, text, record):
    if _TEST.search(path) or len(text)>256*1024:
        return []
    lang = LANGUAGES.get(PurePosixPath(path).suffix.lower())
    if lang=="Python":
        return list(_python(text))[:512]
    if lang in {"TypeScript","JavaScript","Java","Go","Rust","C#","C","C++","PHP","Kotlin","Swift"}:
        return list(_braces(lang,text,record))[:512]
    return []


def _inline_cases(text, name):
    """Conte somente ramos com trabalho próprio, sem juntar métodos homônimos."""
    from .concentration import alternatives
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    found = [n for n in ast.walk(ast.parse(text)) if isinstance(n, funcs) and n.name == name]
    if len(found) != 1:
        return {}
    groups = defaultdict(dict)
    pending = list(found[0].body)
    while pending:
        node = pending.pop()
        # Uma rota pode testar também o método HTTP. Nunca decomponha um OU.
        candidates = [node]
        if isinstance(node, ast.If):
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                pending.extend(node.orelse)
            if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.And):
                candidates = [ast.If(test=t, body=node.body, orelse=[], lineno=node.lineno)
                              for t in node.test.values[:4]]
        for candidate in candidates:
            for selector, value, body, start in alternatives(candidate):
                if not selector.isidentifier() or len(selector)>32 or len(body)<2:
                    continue
                stack, work = body.copy(), 0
                while stack:
                    stmt = stack.pop()
                    if isinstance(stmt, (*funcs, ast.ClassDef, ast.Lambda)):
                        continue
                    if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr)):
                        work += 1
                    stack.extend(ast.iter_child_nodes(stmt))
                if work >= 3:
                    cases = groups[selector]
                    cases[value] = max(cases.get(value, ()), (work, start, body[-1].end_lineno))
    return groups


def dispatch_hint(project, previous, rows):
    """Precise um aviso existente de complexidade, apenas na edição integrada."""
    from .code_docs import _GENERATED
    from .note_sync import _stamp
    from .placement import language
    eligible = [r for r in rows if r["rule"]=="complexidade" and r["confidence"]=="high"
                and r["path"].endswith(".py")]
    if not eligible or project.skipped:
        return rows
    try:
        if _stamp(project.root, remove=False)[0] != "ready":
            return rows
        for row in sorted(eligible, key=lambda r: -r["metrics"]["complexity"])[:8]:
            path, name = row["path"], row["metrics"]["name"]
            text = project.files[path]
            if len(name)>48 or _GENERATED.search(text[:1024]):
                continue
            old = previous.records.get(path, {}).get("structure", ()) if previous else ()
            prior = [f for f in old if f["name"]==name]
            if len(prior)>1 or prior and prior[0]["complexity"]>=row["metrics"]["complexity"]:
                continue
            groups = _inline_cases(text, name)
            for selector, cases in sorted(groups.items(), key=lambda item: -len(item[1])):
                work, start, end = max(cases.values())
                if len(cases)<6 or work<6 or end-start<8:
                    continue
                if prior:
                    before = _inline_cases(previous.files[path], name).get(selector, {})
                    if sum(c[0] for c in cases.values()) <= sum(c[0] for c in before.values()):
                        continue
                # Preserve a chave de dispensa e nunca exponha os literais do programa.
                note = (f"{name}() handles {len(cases)} cases for {selector} inline. "
                        f"Consider extracting the branch at lines {start}–{end}. Preserve checks and test the contract."
                        if language()=="en" else
                        f"{name}() concentra {len(cases)} casos de {selector}. "
                        f"Avalie extrair o ramo das linhas {start}–{end}. Preserve as validações e teste o contrato.")
                return [dict(r, dispatch=True, note=note) if r is row else r for r in rows]
    except (OSError, ValueError, SyntaxError, RecursionError, KeyError, TypeError, RuntimeError):
        pass
    return rows


def graph(project):
    """Chamadas resolvidas e imports locais. Não transforme nomes parecidos em arestas."""
    if hasattr(project,"_structure_graph"):
        return project._structure_graph
    nodes = {p for p in project.records if not _TEST.search(p)}
    edges = {p: {r["path"] for r in project.by_file.get(p,()) if r["path"] in nodes and r["path"]!=p}
             for p in sorted(nodes)}
    for p in edges:
        edges[p].update(r["path"] for r in project.outgoing.get(p,()) if r["path"] in nodes and r["path"]!=p)
    project._structure_graph = edges
    return edges


def cycles(edges):
    """Componentes fortemente conexos, sem recursão nem enumeração de todos os ciclos."""
    seen, order, incoming = set(), [], defaultdict(list)
    for path, deps in edges.items():
        for dep in deps:
            incoming[dep].append(path)
    for origin in edges:
        if origin in seen:
            continue
        stack = [(origin,False)]
        while stack:
            path, done = stack.pop()
            if done:
                order.append(path)
            elif path not in seen:
                seen.add(path)
                stack.append((path,True))
                stack.extend((q,False) for q in edges[path] if q not in seen)
    seen.clear()
    for origin in reversed(order):
        if origin in seen:
            continue
        stack, group = [origin], []
        while stack:
            path = stack.pop()
            if path in seen:
                continue
            seen.add(path)
            group.append(path)
            stack.extend(incoming[path])
        if len(group)>1:
            yield sorted(group)


def _row(rule, path, line, note, identity, related=(), **metrics):
    key = sha256(json.dumps([rule,path,identity],ensure_ascii=True).encode()).hexdigest()
    return dict(rule=rule,path=path,line=line,note=note,key=key,confidence="medium",
                related=list(related)[:8],metrics=metrics)


def tested_extractions(project, findings):
    """Abaixo do aviso de tamanho, exija concentração e um teste ligado à função."""
    targets = {}
    for row in findings:
        if row["rule"] not in {"grupos_independentes", "responsabilidades_concentradas"}:
            continue
        path = row["path"]
        tested = {r["target"] for r in project.incoming.get(path, ()) if _TEST.search(r["path"])}
        if tested:
            targets[path] = tested
    return targets


def _dense_source(project, path, line, count):
    """Preserve the diagnostic for compact output. Interrupt only on editable source."""
    row = _row("codigo_compactado",path,line,
               f"Linha com {count} caracteres. Confira se a fonte precisa de formatação.",
               "dense",size=count)
    if count < 2000 or project.skipped or not path.endswith((".css",".js",".ts",".jsx",".tsx")):
        return row
    import re
    from .code_docs import _GENERATED
    from .frameworks import _TRIVIA
    from .maintenance import integrated
    from .placement import language
    text = project.files[path]
    if (_GENERATED.search(text[:1024]) or len(text)>256*1024
            or re.search(r"(?:^|[/_.-])(?:min|gen|bundle|generated|vendor|dist|build|fixtures?|third_party)(?:[/_.-]|$)",path,re.I)
            or not integrated(project)):
        return row
    # Preserve physical lines while masking quoted data, templates and comments.
    normalized = "\n".join(text.splitlines())
    code = _TRIVIA.sub(lambda m:"\n"*m[0].count("\n"),normalized).split("\n")[line-1]
    if (len(code)<1200 or code.count(";")<18 or min(code.count("{"),code.count("}"))<8
            or "data:" in code or "sourceMappingURL=" in text):
        return row
    row.update(confidence="high",note=(
        f"{count} characters on one line. Format the editable source so rules can be changed independently."
        if language()=="en" else
        f"{count} caracteres em uma linha. Formate a fonte editável para facilitar alterações em regras isoladas."))
    return row


def audit(project):
    """Custos e concentração ficam no diagnóstico, sem bloquear a edição."""
    edges = graph(project)
    for members in cycles(edges):
        peers = [dict(path=p,line=1,name="dependência") for p in members[1:9]]
        yield _row("ciclo",members[0],1,f"{len(members)} arquivos se referenciam em ciclo.",
                   members,peers,size=len(members))
    for path, deps in edges.items():
        if path.endswith((".js",".jsx",".ts",".tsx",".html",".css")):
            lines=project.files[path].splitlines()
            long=[(i,len(s)) for i,s in enumerate(lines,1) if len(s)>=600 and
                  sum(s.count(mark) for mark in (";", "}", "</"))>=12]
            if long:
                line,count=max(long,key=lambda p:p[1])
                yield _dense_source(project,path,line,count)
        for fn in project.records[path].get("structure",()):
            cc, depth = fn["complexity"], fn["depth"]
            if cc>=12 or depth>=4:
                row=_row("complexidade",path,fn["line"],
                           f"{fn['name']} · complexidade estimada {cc}, profundidade {depth}.",
                           fn["name"],complexity=cc,depth=depth,name=fn["name"])
                if path.endswith(".py") and cc>=35 and fn["end"]-fn["line"]>=60:
                    row.update(confidence="high",note=row["note"]+" Avalie separar operações em funções testáveis.")
                yield row
        if len(deps)>=12:
            yield _row("acoplamento",path,1,f"{len(deps)} dependências locais diretas. Confira a divisão.",
                       "deps",size=len(deps))
        # Só agrupe funções com destinos conhecidos. Helpers locais compartilhados unem grupos.
        buckets = defaultdict(set)
        for r in project.outgoing.get(path,()):
            if r["caller"]!="<arquivo>":
                dest = r["path"] if r["path"]!=path else "#"+r["name"]
                buckets[r["caller"]].add(dest)
        if not 3 <= len(buckets)<=128:
            continue
        groups = []
        for name, used in sorted(buckets.items()):
            related = {name}
            used = used | {"#"+name}
            remaining = []
            for names, targets in groups:
                if used & targets:
                    related.update(names)
                    used.update(targets)
                else:
                    remaining.append((names,targets))
            groups = remaining+[(related,used)]
        independent = [sorted(names) for names,targets in groups if any(t in edges for t in targets)]
        if len(independent)>=3:
            yield _row("grupos_independentes",path,1,
                       f"{len(independent)} grupos de funções usam dependências distintas. Avalie separação.",
                       "groups",size=len(independent),groups=[g[:5] for g in independent[:8]])
