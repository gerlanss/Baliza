"""Local clock and event relay. Invoked from each project, never runs the judge."""
import sys,json,time,subprocess,os,re,stat
from itertools import islice
from pathlib import Path
root=Path.cwd().resolve()
here=root/'.trial'
assert here==Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding="utf-8",newline="\n")
sys.stderr.reconfigure(encoding="utf-8",newline="\n")
env=dict(os.environ,TEMP=str(here),TMP=str(here),PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1",BALIZA_SESSION="pawline",BALIZA_LANGUAGE="en")
runtime=root/'.baliza/runtime'
active=runtime.is_dir()
phase=int((here/'phase').read_text())
def log(event,**kw):
    with (here/'events.jsonl').open("a",encoding="utf8") as f:
        f.write(json.dumps(dict(time=time.time(),phase=phase,event=event,**kw))+'\n')

SOURCE_TYPES={'.py','.html','.css','.js','.svg'}
DOCS={'readme.md','docs/baliza.md'}
LIMIT=350
HITS=60
INTEGRATION_HELP="""Use @@BALIZA followed by one query per line.
scan | health | debt | review [--changed] | scenarios [--changed] | mutate | organize
impact PATH [--line N | --symbol NAME] | explain PATH [--line N | --symbol NAME]
maintain [--changed | --file PATH] [--language en] | maintain --preview
test --run [--reuse] uses the same fixed local runner as @@RUN.
Reuse requires a matching successful result. Custom commands are unavailable."""
ADVICE={'lacuna_teste':'scenarios --changed', 'contexto_manutencao':'maintain --changed --language en',
        'referencia_desatualizada':'maintain --preview'}

def output(text,errors=''):
    """Count emitted Unicode characters, including numbering and LF line endings."""
    counts=dict(chars=0,lines=0)
    for stream,part in ((sys.stdout,text),(sys.stderr,errors)):
        if not part:continue
        if isinstance(part,bytes):part=part.decode('utf8',errors='replace')
        part=part.replace('\r\n','\n').replace('\r','\n')
        counts['chars']+=stream.write(part)
        stream.flush()
        counts['lines']+=part.count('\n')+int(not part.endswith('\n'))
    return counts

def visible(info):
    flags=stat.FILE_ATTRIBUTE_HIDDEN|stat.FILE_ATTRIBUTE_REPARSE_POINT|stat.FILE_ATTRIBUTE_SYSTEM
    return not (getattr(info,'st_file_attributes',0)&flags or stat.S_ISLNK(info.st_mode))

def sources(raw=None,*,single=False,images=False):
    """Match actual directory entries, never stat a path supplied by the caller."""
    target=()
    if raw is not None:
        target=tuple(raw.replace('\\','/').split('/'))
        if any(not s or s.startswith('.') or ':' in s or s.endswith((' ','.')) for s in target):
            raise ValueError
        target=tuple(os.path.normcase(s) for s in target)
    pending=[(root,0)]
    while pending:
        folder,depth=pending.pop()
        if not visible(folder.lstat()):continue
        for path in sorted(folder.iterdir()):
            if path.name.startswith('.') or path.name in ('__pycache__','node_modules'):continue
            if depth<len(target) and os.path.normcase(path.name)!=target[depth]:continue
            info=path.lstat()
            if not visible(info):continue
            if stat.S_ISDIR(info.st_mode):
                if not single or depth+1<len(target):pending.append((path,depth+1))
            elif (depth+1>=len(target) and stat.S_ISREG(info.st_mode) and info.st_nlink==1
                  and (path.suffix.lower() in SOURCE_TYPES or images and path.suffix.lower()=='.png'
                       or path.relative_to(root).as_posix().lower() in DOCS)):
                yield path,info

def source_lines(path,info):
    with path.open('r',encoding='utf-8-sig') as src:
        current=os.fstat(src.fileno())
        if not os.path.samestat(info,current) or current.st_nlink!=1 or not visible(current):
            raise ValueError
        for n,line in enumerate(src,1):
            if '\0' in line:raise ValueError
            yield n,line.rstrip('\n')

def context(command,args):
    if command=='files' and not args:
        return ''.join(name+'\n' for name in sorted(p.relative_to(root).as_posix() for p,_ in sources(images=True)))
    if command=='read' and 1<=len(args)<=3:
        start=int(args[1]) if len(args)>1 else 1
        end=int(args[2]) if len(args)>2 else start+LIMIT-1
        if not 1<=start<=end or end-start>=LIMIT:raise ValueError
        path,info=next(sources(args[0],single=True),(None,None))
        if path is None:raise ValueError
        return ''.join(f'{n}: {line}\n' for n,line in islice(source_lines(path,info),start-1,end))
    if command=='find' and 1<=len(args)<=2:
        needle=args[0]
        if not 1<=len(needle)<=200 or '\n' in needle or '\r' in needle:raise ValueError
        seen=False
        hits=[]
        for path,info in sources(args[1] if len(args)==2 else None):
            seen=True
            for n,line in source_lines(path,info):
                index=line.find(needle)
                if index<0:continue
                lo=max(0,index-60)
                hi=index+len(needle)+100
                snippet=('…' if lo else '')+line[lo:hi]+('…' if hi<len(line) else '')
                hits.append(f'{path.relative_to(root).as_posix()}:{n}: {snippet}\n')
                if len(hits)==HITS:return ''.join(hits)
        if len(args)==2 and not seen:raise ValueError
        return ''.join(hits)
    raise ValueError

def finding_path(text,rule):
    match=re.search(r'\['+re.escape(rule)+r'\]\s+((?:\w[\w.-]*/)*\w[\w.-]*\.(?:py|js|html|css|svg)):',text)
    return match[1] if match else ''

def optional_review(response):
    """Revisit a suggestion at most once per phase. Blocking decisions are handled separately."""
    message=response.get('systemMessage','')
    rule=next((key for key in ADVICE if f'[{key}]' in message),None)
    if not rule:return False
    with (here/'events.jsonl').open(encoding='utf8') as events:
        for line in events:
            event=json.loads(line)
            if event.get('event')=='review' and event.get('phase')==phase:return False
    query=ADVICE[rule]
    path=finding_path(message,rule)
    if rule=='contexto_manutencao' and path:query=f'maintain --file {path} --language en'
    print(f'Optional feedback. Use @@BALIZA {query} for context or submit unchanged with @@FINISH.')
    log('review')
    return True

def hook(name):
    if not active:return
    base=json.loads((root/'.baliza/install.json').read_bytes())['baseline']
    payload=dict(cwd=str(root),session_id="pawline",hook_event_name=name,tool_name="apply_patch")
    if name=="SessionStart":payload["source"]="resume" if phase in (2,3) else "startup"
    p=subprocess.run([sys.executable,'-I','-B','-S',str(runtime/'baliza/hook_runtime.py'),'--root',str(root),'--base',base,'--event',name,'--portable'],env=env,input=json.dumps(payload).encode(),capture_output=True,timeout=50,check=True)
    data=json.loads(p.stdout)
    text=json.dumps(data,ensure_ascii=False)
    counts=output(text+'\n' if data else '')
    notes=[]
    if 'zerar saldo via ajuste' in text:notes.append('adjust stock to zero')
    if 'vender a última unidade' in text:notes.append('sell the last unit')
    if 'modulos_na_raiz' in text:hint='Group related modules outside the root'
    elif 'contexto_manutencao' in text:hint='Add a local maintenance note'
    elif 'referencia_desatualizada' in text:hint='Update a path in a code note'
    elif notes:hint="Test boundary · "+' / '.join(notes)
    elif 'lacuna_teste' in text:hint='New boundary case to verify'
    elif 'complexidade' in text:hint='Review concentrated logic'
    elif 'compactado' in text:hint='Check unusually long lines'
    else:hint='Review feedback delivered'
    for rule in (*ADVICE,'modulos_na_raiz','complexidade','compactado'):
        if path:=finding_path(text,rule):
            hint=f'{path} · {hint}'
            break
    log(name,response=bool(data),note_en=hint if data else '',**counts)
    return data
def baliza(args):
    return [sys.executable,'-I','-B','-S','-X','utf8','-c',"import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('baliza',run_name='__main__')",str(runtime),'--root',str(root),'--portable',*args]

def unit_command():
    """Use a single suite so the result always covers both supported locations."""
    files=[p.relative_to(root) for p,_ in sources()]
    tests=sorted(p.as_posix() for p in files if p.match('test*.py') and (len(p.parts)==1 or p.parts[0]=='tests'))
    if not tests:return None
    top=any('/' not in name for name in tests)
    nested=any(name.startswith('tests/') for name in tests)
    if top and nested and Path('tests/__init__.py') not in files:
        # Root discovery skips a namespace directory. -S prevents a site package
        # named tests from shadowing it. Select only module paths we discovered.
        if not all(re.fullmatch(r'(?:\w+/)*test\w*\.py',name) for name in tests):
            sys.exit('Cannot load all local checks. Use importable Python module names.')
        return ['python','-B','-S','-m','unittest','-v',*tests]
    return ['python','-B','-m','unittest','discover','-s','tests' if nested and not top else '.','-v']

cmd=sys.argv[1]
if cmd in ('read','find','files'):
    try:
        text=context(cmd,sys.argv[2:])
    except (ValueError,OSError):
        sys.exit('Use files, read FILE [START] [END] (1-based, up to 350 lines), or find TEXT [PATH] '
                 '(up to 60 matches). Use a local source path, README.md or docs/BALIZA.md.')
    log('context',name=cmd,**output(text))
elif cmd=='start':
    log("ready")
    gate=here/('go'+str(phase))
    print("Waiting for the shared clock",flush=True)
    for i in range(600):
        if gate.exists() and gate.stat().st_size:break
        time.sleep(.25)
    else:sys.exit("Start gate not yet open. Repeat start.")
    while time.time()<float(gate.read_text()):time.sleep(.05)
    log("start")
    print((here/'task.md').read_text('utf8'),flush=True)
    if active:
        print("Baliza 1.0.6 · @@BALIZA help lists available queries · docs/BALIZA.md",flush=True)
        hook("SessionStart")
elif active and cmd=='help' and not sys.argv[2:]:
    log('consult',name='help',code=0,**output(INTEGRATION_HELP+'\n'))
elif cmd=='edit':
    log("edit")
    hook("PostToolUse")
elif cmd=='test' and (not sys.argv[2:] or active and sys.argv[2:] in (['baliza'],['reuse'])):
    # An optional RUN on an empty project must not coach either builder.
    args=unit_command()
    if not args:
        log('run_empty')
        print('No runnable checks.')
        sys.exit(0)
    options=['--reuse'] if sys.argv[2:]==['reuse'] else []
    log('testing')
    # The local relay sets PYTHONSAFEPATH. Add just this workspace for unittest
    # so explicit modules and imports from tests/ can resolve the application.
    p=subprocess.run(baliza(['test','--run',*options,'--',*args]) if active else args,
                     capture_output=True,env=dict(env,PYTHONPATH=str(root)),timeout=255)
    print((p.stdout+p.stderr).decode('utf8',errors='replace')[-5000:])
    if active:
        try:
            result=json.loads(p.stdout)
            count=result.get('tests',{}).get('count',0)
            change=result.get('organization',{})
            if change:
                log('organize',applied=change['status']=='applied',count=len(change.get('moves',{})))
        except Exception: count=0
    else:
        m=re.search(rb'Ran (\d+) tests?',p.stderr)
        count=int(m[1]) if m else 0
    code=p.returncode or (0 if count else 2)
    log("tested",code=code,count=count)
    sys.exit(code)
elif cmd=='finish':
    # The neutral trial accepts a submission without a prior local run.
    # Independent checks still run on the frozen submissions.
    response=hook("Stop") or {}
    if response.get('decision')=='block':sys.exit(1)
    if not optional_review(response):log('finish')
elif active and cmd in ('scan','impact','health','review','maintain','debt','scenarios','explain','mutate','organize') and not {'--run','--apply','--verify'}.intersection(sys.argv[2:]):
    p=subprocess.run(baliza(sys.argv[1:]),env=env,timeout=60,capture_output=True)
    log("consult",name=cmd,code=p.returncode,**output(p.stdout,p.stderr))
    sys.exit(p.returncode)
else:sys.exit(2)
