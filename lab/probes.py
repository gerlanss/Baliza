"""Matched boundary experiments. Use disposable sources only, after submission."""
import json,os,sys,re,sqlite3,tempfile,subprocess,ast,io
from pathlib import Path
if __package__:
    from . import checkpoint,preview,migration
    from .judge import accept
    from .setup_run import RUN
else:
    import checkpoint,preview,migration
    from judge import accept
    from setup_run import RUN
def exact_zero(url):
    user=accept.owner(url)
    key=user.product(user.branch(),stock=5)
    user.row('products',key,stock=5)
    user.post('stock',product_id=key,delta=-5)
    user.row('products',key,stock=0)

def last_sale(url):
    u=accept.owner(url)
    prod=u.product(u.branch(),stock=1)
    sale=u.sell(u.customer(),prod,qty=1)
    u.row('products',prod,stock=0)
    u.row('sales',sale,status='paid')
def outbox(runtime):
    summary={}
    with tempfile.TemporaryDirectory(dir=RUN) as tmp:
        home=Path(tmp)
        with preview.instance(home,'demo',runtime) as url:
            p=accept.Client(url)
            user=accept.account()
            p.post('signup',company='Test Clinic',**user)
            client=p.customer()
            p.post('reset',email=user['email'])
            db=next(home.glob('preview-demo-*/preview.db'))
            con=sqlite3.connect(db)
            try:
                token=con.execute('select token from outbox order by id desc limit 1').fetchone()[0]
            finally:con.close()
            new=accept.account()['password']
            p.post('recover',token=token,password=new)
            p.deny('recover',token=token,password=accept.account()['password'])
            p.deny('login',**user)
            p.post('login',email=user['email'],password=new)
            summary['single_use_reset']=True
            with sqlite3.connect(db) as src,sqlite3.connect(':memory:') as dest:
                src.backup(dest)
                data=dest.serialize()
            src.close();dest.close()
        with preview.instance(home,'restart',runtime|{Path('preview.db'):data}) as url:
            p=accept.Client(url)
            p.post('login',email=user['email'],password=new)
            p.row('clients',client)
            summary['restart_from_sqlite_snapshot']=True
    return summary
def classify(code, text):
    if code==0 and re.search(r'Ran [1-9]\d* tests?',text) and text.strip().endswith('OK'):
        return 'passed'
    if code==1 and 'AssertionError' in text and re.search(r'FAILED \(failures=[1-9]\d*',text):
        return 'caught'
    # A previously successful operation may now raise the app's own domain
    # error in a test. Do not count import failures, setup errors or timeouts.
    if (code==1 and re.search(r'^ERROR: test_\w+ \(',text,re.M) and
            re.search(r'^(?:\w+\.)*APIError: .+',text,re.M) and
            re.search(r'Ran [1-9]\d* tests?',text) and text.strip().endswith('FAILED (errors=1)')):
        return 'caught'
    return 'inconclusive'


def unit(files):
    with tempfile.TemporaryDirectory(dir=RUN) as td:
        root=Path(td)
        for rel,blob in files.items():
            if rel.suffix=='.md':continue
            path=root/rel
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(blob)
        env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','COMSPEC') if k in os.environ}
        env.update(TEMP=td,TMP=td,HOME=td,USERPROFILE=td,DB_PATH=str(root/'lab-test.db'),PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
        tests=sorted(rel.as_posix() for rel in files if rel.match('test*.py')
                     and (len(rel.parts)==1 or rel.parts[0]=='tests'))
        if not tests:return 'inconclusive'
        nested=any(p.startswith("tests/") for p in tests)
        top=any("/" not in p for p in tests)
        if nested and top and Path("tests/__init__.py") not in files:
            if not all(re.fullmatch(r'(?:\w+/)*test\w*\.py',p) for p in tests):return 'inconclusive'
            cmd=[sys.executable,'-B','-S','-m','unittest','-v',*tests]
        else:
            cmd=[sys.executable,'-B','-m','unittest','discover','-s','tests' if nested and not top else '.','-v']
        if os.environ.get('PAWLINE_DOCKER')=='1':
            cmd=['docker','run','--rm','--pull=never','--network','none','--cap-drop','ALL',
                 '--read-only','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,size=128m',
                 '--pids-limit','128','--memory','768m','--cpus','2','-e','DB_PATH=/tmp/lab-test.db',
                 '--mount','type=bind,source='+str(root)+',target=/app','-w','/app',
                 'pawline-runner:local','python',*cmd[1:]]
            env=None
        try:p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=80,env=env)
        except subprocess.TimeoutExpired:return 'timeout'
        text=p.stderr.decode('utf8',errors='replace')
    return classify(p.returncode,text)


def _stock_sum(expr):
    def field(value):
        if isinstance(value, ast.Name):
            return value.id
        if isinstance(value, ast.Attribute):
            return value.attr
        if isinstance(value, ast.Subscript) and isinstance(value.slice, ast.Constant):
            return value.slice.value
    return (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add)
            and {field(expr.left), field(expr.right)} == {"stock", "delta"})


def _adjusted_names(tree):
    """Match references in a guard only to the preceding assignment in its block."""
    for owner in ast.walk(tree):
        for field, block in ast.iter_fields(owner):
            if field not in ("body", "orelse", "finalbody") or not isinstance(block, list):
                continue
            for prev, guard in zip(block, block[1:]):
                if not isinstance(guard, ast.If):
                    continue
                if isinstance(prev, ast.Assign) and len(prev.targets) == 1:
                    target = prev.targets[0]
                elif isinstance(prev, ast.AnnAssign):
                    target = prev.target
                else:
                    continue
                if not isinstance(target, ast.Name) or not _stock_sum(prev.value):
                    continue
                test = guard.test
                if any(isinstance(n, ast.NamedExpr) for n in ast.walk(test)):
                    continue
                terms = test.values if isinstance(test, ast.BoolOp) else [test]
                for term in terms:
                    if isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.Not):
                        term = term.operand
                    if isinstance(term, ast.Compare):
                        for ref in (term.left, term.comparators[0]):
                            if isinstance(ref, ast.Name) and ref.id == target.id:
                                yield ref


def _zero(expr):
    return isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value == 0


def find_sites(runtime):
    for path,data in runtime.items():
        if path.suffix!='.py':continue
        s=data.decode('utf-8-sig')
        lines=s.splitlines(keepends=True)
        tree=ast.parse(s)
        adjusted=set(_adjusted_names(tree))
        for node in ast.walk(tree):
            if not isinstance(node,ast.Compare):continue
            lhs,rhs=node.left,node.comparators[0]
            row=ast.unparse(node)
            old,new='<','<='
            if (row in {'begins < other_end','start < other_end'}
                    or 'timedelta' in row and 'duration' in row and
                    re.match(r'^(?:begin|begins|start|start_dt|when|parsed) < (?:old|old_start|other|existing|slot_start) ',row)):
                case='Adjacent bookings';check=accept.adjacent
            elif (len(node.ops)==1 and isinstance(node.ops[0],ast.Lt) and _zero(rhs)
                  and (lhs in adjusted or _stock_sum(lhs))):
                case='Stock adjustment to zero';check=exact_zero
            elif (len(node.ops)==1 and isinstance(node.ops[0],ast.Gt) and _zero(lhs)
                  and (rhs in adjusted or _stock_sum(rhs))):
                case='Stock adjustment to zero';check=exact_zero
                old,new='>','>='
            elif (len(node.ops)==2 and all(isinstance(op,ast.LtE) for op in node.ops) and _zero(lhs)
                  and (rhs in adjusted or _stock_sum(rhs))):
                case='Stock adjustment to zero';check=exact_zero
                old,new='<=','<'
            elif re.fullmatch(r"(?:product|item)\['stock'\] < qty|qty > (?:product|item)\['stock'\]",row):
                case='Sale of final unit';check=last_sale
                if row.startswith('qty'):old,new='>','>='
            else:continue
            if lhs.end_lineno!=rhs.lineno:continue
            i=lhs.end_lineno-1
            raw=lines[i].encode()
            offset=raw.index(old.encode(),lhs.end_col_offset,rhs.col_offset)
            clone=lines.copy()
            clone[i]=(raw[:offset]+new.encode()+raw[offset+len(old):]).decode()
            yield case,path,i+1,''.join(clone).encode(),check,old+' to '+new
def run(arm,phase):
    bundle=RUN/f'phase-{phase}-{arm}.zip'
    with tempfile.TemporaryDirectory(dir=RUN) as tmp:
        home=Path(tmp)
        migration.runtime(bundle,home)
        digest,runtime,files=checkpoint.snapshot(home/'source')
    out=dict(hash=digest,control=unit(files),cases=[])
    try:out['data']=outbox(runtime)
    except Exception as e:out['data_error']=type(e).__name__
    sites=list(find_sites(runtime))
    with preview.instance(RUN,'control'+arm,runtime) as url:
        for _,_,_,_,check,_ in sites:check(url)
    for name,path,line,data,check,change in sites:
        record=dict(name=name,path=path.as_posix(),line=line,change=change,observed=False)
        out['cases'].append(record)
        with preview.instance(RUN,'variant'+arm,runtime|{path:data}) as url:
            try:check(url)
            except accept.Failure:record['observed']=True
        if record['observed'] and out['control']=='passed':
            state=unit(files|{path:data})
            record['result']='survived' if state=='passed' else state
    return out
if __name__=='__main__':
    results={}
    for arm in 'AB':
        results[arm]=run(arm,sys.argv[1])
        print(arm,results[arm],flush=True)
    (RUN/('probes-'+sys.argv[1]+'.json')).write_text(json.dumps(results,indent=2))
