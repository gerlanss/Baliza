"""Mutações dirigidas a fronteiras alteradas. O plano nunca executa o projeto."""
import ast
from collections import defaultdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic

from .frameworks import _Source
from .git_scope import before_bounded, scope
from .portable import Project, _TEST, _enclosing
from .trial_copy import Inputs, environment

_SWAP = {"<":"<=",">":">=","<=":"<",">=":">","==":"!=","!=":"==","===":"!==","!==":"==="}
_COMPARE = re.compile(r"(?<![!=<>])(?:===|!==|==|!=|<=|>=|<|>)(?![=<>])")
_PY = (ast.Lt,ast.Gt,ast.LtE,ast.GtE,ast.Eq,ast.NotEq)
_UNIT = """import importlib.util, sys, os, unittest
sys.path.insert(0, os.getcwd())
sys.path.insert(1, os.path.join(os.getcwd(),'src'))
spec=importlib.util.spec_from_file_location('baliza_local_test',sys.argv[1])
module=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=module
spec.loader.exec_module(module)
result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(module))
sys.exit(0 if result.wasSuccessful() else 1)
"""
_PYTEST = """import sys,os,pytest
sys.path[:0]=[os.getcwd(),os.path.join(os.getcwd(),'src')]
sys.exit(pytest.main(['-q','--disable-warnings','-p','no:cacheprovider',sys.argv[1]]))
"""


def _positions(text):
    lines = text.splitlines(keepends=True)
    pos = [0]
    for line in lines:
        pos.append(pos[-1] + len(line))
    return lines, pos


def _operator(positions, left, right):
    """A AST do Python usa bytes. A mutação precisa do deslocamento em caracteres."""
    if left.end_lineno != right.lineno:
        return None
    lines, pos = positions
    n = right.lineno
    raw = lines[n-1].encode("utf8")
    m = _COMPARE.search(raw[left.end_col_offset:right.col_offset].decode())
    if m:
        start = pos[n-1] + len(raw[:left.end_col_offset].decode()) + m.start()
        return n, start, m[0]


def _sites(path, text):
    if path.endswith(".py"):
        try:
            tree=ast.parse(text)
        except (ValueError,SyntaxError,RecursionError):
            return
        positions = _positions(text)
        for node in ast.walk(tree):
            if not isinstance(node,ast.Compare):
                continue
            left=node.left
            for op,right in zip(node.ops,node.comparators):
                if isinstance(op, _PY) and (site := _operator(positions, left, right)):
                    yield site
                left=right
    else:
        src=_Source(text)
        for match in _COMPARE.finditer(src.code):
            x,y=match.span()
            prefix=src.code[max(0,x-180):x]
            suffix=src.code[y:y+80]
            # Evite parâmetros de tipo, tags JSX, operadores de deslocamento e setas.
            if (not re.search(r"[\w$)\]]\s*$",prefix) or not re.match(r"\s*[-+(\w$]",suffix)
                    or not re.search(r"\b(?:if|return|while)\b|[=(?:&|]",prefix.split("\n")[-1])):
                continue
            if match[0] in {"<",">"} and (x==0 or not text[x-1].isspace() or not text[y:y+1].isspace()):
                if not re.match(r"\s*\d",suffix):
                    continue
            yield src.line(x),x,match[0]


def _related(project,path,fn):
    """Apenas testes com chamada à função, direta ou por um chamador conhecido."""
    result=set()
    def callers(file,name):
        return [r for r in project.incoming.get(file,()) if r["target"]==name]
    direct=callers(path,fn["name"])
    for r in direct[:128]:
        if _TEST.search(r["path"]):
            result.add(r["path"])
        elif r["name"]!="<arquivo>":
            result.update(c["path"] for c in callers(r["path"],r["name"]) if _TEST.search(c["path"]))
    if path.endswith(".py"):
        return sorted(p for p in result if p.endswith(".py") and
                      re.search(r"\b(?:unittest|pytest|def\s+test_)",project.files[p]))
    return sorted(p for p in result if any(r["source"]=="node:test" for r in project.records[p]["imports"]))


def _endpoint(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        match = re.fullmatch(r"(?:/api/)?([\w-]+)/?", node.value)
        if match:
            return match[1]


def _selector(node):
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        keys = {key for child in node.values if (key := _selector(child))}
        return next(iter(keys)) if len(keys) == 1 else None
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)):
        return None
    left = node.left
    if (isinstance(left, ast.Name) and left.id in {"path", "route", "endpoint", "action", "resource", "url"}
            or isinstance(left, ast.Attribute) and isinstance(left.value, ast.Name)
            and left.value.id == "self" and left.attr == "path"):
        return _endpoint(node.comparators[0])


def _body(statements, *, stop_at_dispatch=False):
    stack = list(statements)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if stop_at_dispatch and isinstance(node, ast.If) and _selector(node.test):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _requests(cls):
    """Somente chamadas literais em métodos de teste do unittest."""
    if not any(isinstance(b, ast.Name) and b.id == "TestCase"
               or isinstance(b, ast.Attribute) and b.attr == "TestCase"
               and isinstance(b.value, ast.Name) and b.value.id == "unittest" for b in cls.bases):
        return
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("test"):
            continue
        for call in _body(fn.body):
            if (isinstance(call, ast.Call) and call.args and isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"req", "post"} and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "self" and (key := _endpoint(call.args[0]))):
                yield key


def _guards(branch, positions):
    """Prefira limites que comparam dados armazenados com uma quantidade ou cálculo."""
    for node in _body(branch.body, stop_at_dispatch=True):
        if not isinstance(node, ast.If) or not any(isinstance(s, ast.Raise) for s in node.body):
            continue
        conditions = [node.test]
        while conditions:
            check = conditions.pop()
            if isinstance(check, ast.BoolOp):
                conditions.extend(check.values)
                continue
            if (not isinstance(check, ast.Compare) or len(check.ops) != 1
                    or not isinstance(check.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE))):
                continue
            site = _operator(positions, check.left, check.comparators[0])
            if site:
                field = any(isinstance(child, ast.Subscript) for child in ast.walk(check))
                dynamic = any(isinstance(side, (ast.Name, ast.BinOp)) for side in (check.left, check.comparators[0]))
                yield site[1], 0 if field and dynamic else 1 if field else 2


def _http_links(project, selected):
    """A suíte é uma hipótese de alcance. Só a mutação executada mede detecção."""
    names = {"route", "handle_api"}
    sources = {p for name in names for p, _ in project.symbols.get(name, ())
               if p.endswith(".py") and not _TEST.search(p)}
    if not sources.intersection(selected):
        return {}
    tests = {p for p in project.records if p.endswith(".py") and _TEST.search(p)
             and "unittest" in project.files[p]}
    owners, requests, sites = defaultdict(set), defaultdict(set), []
    for path in sorted(sources | tests):
        text = project.files[path]
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return {}
        positions = _positions(text) if path in selected else None
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef):
                continue
            if path in tests:
                for key in _requests(cls):
                    requests[key].add(path)
                continue
            for fn in cls.body:
                if not isinstance(fn, ast.FunctionDef) or fn.name not in names:
                    continue
                for branch in _body(fn.body):
                    if not isinstance(branch, ast.If) or not (key := _selector(branch.test)):
                        continue
                    owners[key].add((path, cls.lineno))
                    if positions:
                        sites.extend((path, offset, rank, key) for offset, rank in _guards(branch, positions))
    common = owners.keys() & requests.keys()
    suites = {p for key in common for p in requests[key]}
    unique = len({owner for group in owners.values() for owner in group}) == 1
    fallback = unique and len(suites) == 1 and len(common) >= 2
    links = {}
    for path, offset, rank, key in sites:
        if len(owners[key]) != 1:
            continue
        matches = requests.get(key) or (suites if fallback else set())
        if len(matches) == 1:
            links[path, offset] = (rank, key, next(iter(matches)), "http_route" if key in requests else "http_suite")
    return links


def _alternatives(text,start,token):
    """Além da igualdade, desloque em uma unidade um limiar inteiro em centavos."""
    yield token,_SWAP[token]
    if not re.search(r"(?i)\b\w*(?:cents|centavos)\s*$",text[max(0,start-96):start]):
        return
    right=re.match(r"\s*(\w+)(?=\s*(?:[);,}]|\r?\n|$))",text[start+len(token):start+120])
    if not right:
        return
    old=token+right[0]
    if token in {">","<"} and (right[1].isdigit() or right[1].lower().endswith(("cents","centavos"))):
        sign="+" if token==">" else "-"
        yield old, f"{token} {right[1]} {sign} 1"
    elif token in {"==","==="} and right[1]=="0":
        yield old,"<= 1"


def plan(project, args):
    root=project.root
    if not (root/".git").exists():
        raise ValueError("a mutação requer uma raiz Git e uma base")
    paths,ref=scope(root,args.base,False)
    if args.file:
        if args.file not in project.records:
            raise ValueError("arquivo fora do índice")
        paths &= {args.file}
    selected=sorted(p for p in paths if p in project.records and not _TEST.search(p)
                    and p.endswith((".py",".ts",".js",".tsx",".jsx",".mjs",".cjs",".mts",".cts"))
                    and not any(part.startswith(".") for part in Path(p).parts))
    result=dict(base=ref,partial=bool(project.skipped),candidates=[],unlinked=0)
    if len(selected)>256 or project.skipped:
        result["partial"]=True
        return result
    old=before_bounded(root,ref,selected)
    if old is None:
        result["partial"]=True
        return result
    http = _http_links(project, selected)
    python = []
    for path in selected:
        try:
            prior=(old[path] or b"").decode("utf-8-sig")
        except UnicodeError:
            result["partial"]=True
            continue
        text=project.files[path]
        if max(len(text),len(prior))>256*1024 or max(text.count("\n"),prior.count("\n"))>6000:
            result["partial"]=True
            continue
        now=text.splitlines()
        changes=set()
        for op,_,_,i,j in SequenceMatcher(None,prior.splitlines(),now).get_opcodes():
            if op!="equal":
                changes.update(range(i+1,j+1))
        known={}
        for line,start,token in sorted(_sites(path,text)):
            if line not in changes:
                continue
            fn=_enclosing(project.records[path]["symbols"],line)
            if not fn or fn["kind"] not in {"function","method","component"}:
                continue
            if args.symbol and fn["name"]!=args.symbol:
                continue
            if fn["name"] not in known:
                known[fn["name"]]=_related(project,path,fn)
            tests=known[fn["name"]]
            rank, extra = 3, {}
            if link := http.get((path, start)):
                rank, route, suite, association = link
                tests = sorted(set(tests) | {suite})
                extra = dict(route=route, association=association)
            if not tests or len(tests)>8:
                result["unlinked"]+=1
                continue
            for original,replacement in _alternatives(text,start,token):
                row = dict(path=path,line=line,name=fn["name"],original=original,
                           replacement=replacement,tests=tests,offset=start,**extra)
                if len(result["candidates"]) < args.limit:
                    result["candidates"].append(row)
                if http and path.endswith(".py"):
                    python.append((rank, row))
                    python.sort(key=lambda pair: pair[0])
                    del python[args.limit:]
                elif not http and len(result["candidates"])>=args.limit:
                    return result
    if python:
        # Reordene apenas os espaços Python, preservando a seleção das outras linguagens.
        best = iter(row for _, row in python)
        result["candidates"] = [next(best) if row["path"].endswith(".py") else row
                                for row in result["candidates"]]
    return result


def _run_one(root,test,source,deadline):
    if test.endswith(".py"):
        unit=bool(re.search(r"\b(?:from|import)\s+unittest\b",source))
        runner="unit" if unit else "pytest"
        command=[sys.executable,"-I","-B","-c",_UNIT if unit else _PYTEST,test]
    else:
        runner="node"
        node=shutil.which("node")
        if not node:
            return "unknown"
        loader=["--import","tsx"] if (root/"node_modules/tsx").is_dir() else []
        command=[node,*loader,"./"+test]
    left=deadline-monotonic()
    if left<=0:
        raise TimeoutError
    with tempfile.TemporaryFile() as log:
        p=subprocess.run(command,cwd=root,env=environment(root),stdin=subprocess.DEVNULL,
                         stdout=log,stderr=log,timeout=left,shell=False)
        log.seek(max(0,log.tell()-65536))
        output=log.read().decode("utf8",errors="replace")
    if runner=="node":
        passed=re.search(r"(?m)^# pass [1-9]\d*\s*$",output) and re.search(r"(?m)^# fail 0\s*$",output)
        failed=re.search(r"(?m)^# fail [1-9]\d*\s*$",output) and "ERR_ASSERTION" in output
    elif runner=="unit":
        passed=re.search(r"Ran [1-9]\d* tests?",output) and output.strip().endswith("OK")
        failed=re.search(r"FAILED \(failures=[1-9]\d*\)",output)
    else:
        passed=re.search(r"\b[1-9]\d* passed\b",output)
        failed=re.search(r"\b[1-9]\d* failed\b",output) and ("AssertionError" in output or "E       assert" in output)
    return "passed" if not p.returncode and passed else "failed" if p.returncode==1 and failed else "unknown"


def execute(project, result, timeout):
    candidates=result["candidates"]
    if not candidates or result["partial"]:
        result["status"]="incomplete" if result["partial"] else "no_candidates"
        return
    deadline=monotonic()+timeout
    tests=sorted({p for item in candidates for p in item["tests"]})
    try:
        inputs=Inputs(project,tests,deadline)
        def run(paths,path=None,text=None):
            with tempfile.TemporaryDirectory(prefix="baliza-mutation-") as tmp:
                folder=Path(tmp).resolve()
                inputs.materialize(folder,path,text)
                for test in paths:
                    status=_run_one(folder,test,project.files[test],deadline)
                    if status!="passed":
                        return status
                return "passed"
        result["control"]=run(tests)
        if result["control"]!="passed":
            result["status"]="control_failed"
            return
        for item in candidates:
            source=project.files[item["path"]]
            i=item["offset"]
            mutant=source[:i]+item["replacement"]+source[i+len(item["original"]):]
            status=run(item["tests"],item["path"],mutant)
            item["result"]={"passed":"survived","failed":"killed","unknown":"inconclusive"}[status]
        result["status"]="completed"
    except (TimeoutError,subprocess.TimeoutExpired):
        result["status"]="timeout"
    except (OSError,ValueError,TypeError,RecursionError) as exc:
        result.update(status="unavailable",reason=type(exc).__name__)


def report(args):
    if not 1<=args.limit<=20 or not 1<=args.timeout<=180:
        raise ValueError("use 1 a 20 mutações e orçamento de 1 a 180 segundos")
    project=Project(args.root,persist=False)
    result=plan(project,args)
    result.update(status="preview",timeout=args.timeout)
    if args.run:
        execute(project,result,args.timeout)
    for row in result["candidates"]:
        row.pop("offset")
    if args.format=="text":
        print(f"{result['status']} · {len(result['candidates'])} mutações · {result['unlinked']} sem teste associado")
        for row in result["candidates"]:
            print(f"{row['path']}:{row['line']} · {row['name']} · "
                  f"{row['original']} → {row['replacement']} · {row.get('result','não executada')}")
    else:
        print(json.dumps(result,ensure_ascii=True,separators=(",",":")))
    if args.run and (result["status"]!="completed" or any(
            i.get("result")=="inconclusive" for i in result["candidates"])):
        return 2
    return 0
