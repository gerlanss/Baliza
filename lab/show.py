"""Local-only broadcast. Record frame timestamps and source states separately."""
import os,time,re,sqlite3,json,zlib,threading,traceback
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
if __package__:
    from .metrics import inspect_tree
    from .report import documentation
    from .setup_run import LAB, RUN
else:
    from metrics import inspect_tree
    from report import documentation
    from setup_run import LAB, RUN
from playwright.sync_api import sync_playwright

live=(b'',0,{})
COUNTS=('requests','images','input','cached','cache_write','output','reasoning','total','pending_chars','pending_input','pending_output','retries','retry','retry_delay','uncertain')
AMOUNTS=('cost','cost_images','limit','reserved','cost_input','cost_cached','cost_write','cost_output','pending_cost','at')
STATES=('waiting','running','imaging','checking','complete','paused','error','budget','retrying')

def read_meter(root):
    """Whitelist only public counters. No ledger or request data enters the broadcast."""
    path=root/'.trial/meter.json'
    try:
        if not path.is_file() or path.resolve()!=path:return None
        info=path.stat()
        if info.st_nlink!=1 or info.st_size>16384:return None
        data=json.loads(path.read_bytes())
    except (OSError,ValueError,RecursionError,RuntimeError):
        return None
    if not isinstance(data,dict) or data.get('status') not in STATES:return None
    meter={'status':data['status']}
    for key in COUNTS+AMOUNTS:
        value=data.get(key)
        allowed=(int,) if key in COUNTS else (int,float)
        meter[key]=value if type(value) in allowed and 0<=value<2**53 else None
    if meter['cache_write'] is None:meter['cost_write']=None
    return meter

def state():
    _,stamp,meters=live
    data=dict(sample=stamp,playing=not (RUN/'STOP').exists())
    if meters:data['meters']=meters
    return data

def rows(file):
    if file.exists():
        for line in file.read_bytes().splitlines():
            try: yield json.loads(line)
            except ValueError:pass
class Server(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        url=self.path.split('?')[0]
        if url in ('/','/index.html'):
            data=(LAB/'live.html').read_bytes()
            mime='text/html; charset=utf-8'
        elif url=='/frame.jpg' and live[0]:
            data=live[0]
            mime='image/jpeg'
        elif url=='/state':
            data=json.dumps(state()).encode()
            mime='application/json'
        else:return self.send_error(404)
        self.send_response(200)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass
def readtree(root):
    out={}
    for folder,dirs,files in os.walk(root):
        dirs[:]=[n for n in dirs if not n.startswith('.') and n not in {'__pycache__','node_modules','docs','dist','build','target','vendor'} and not Path(folder,n).is_symlink() and not Path(folder,n).is_junction()]
        for f in files:
            p=Path(folder,f)
            if p.suffix.lower() not in {'.py','.js','.css','.html','.ts','.tsx','.jsx','.mjs','.sql'} or p.is_symlink() or f.startswith('.') or p.stat().st_size>900000:continue
            out[p.relative_to(root).as_posix()]=p.read_text(encoding='utf-8-sig',errors='replace')
    return out
def short(s):
    return re.sub(r'(?i)(password|secret|bearer|token)\s*[:=]\s*([^\s;,]{4,})',r'\1 = [hidden]',s).replace('Demo-2026!','••••••••••')
def excerpt(lines,offset):
    # Keep physical lines intact. The stage wraps them to its own display width.
    budget=54*140
    result=[]
    for line in lines[offset:offset+140]:
        text=short(line[:budget])
        result.append(text+'…' if len(line)>budget else text)
        budget-=len(text)
        if budget<=0:break
    return result
class Side:
    def __init__(self,a,root):
        self.root,self.a,self.files,self.events,self.photos,self.verdicts=root,a,{},0,0,0
        self.d=dict(status='At the start line',log=[],shots={},file='',files={},test='—',code=[],line=1,edits=[],save=0)
        self.phase=None
    def tick(self,t,origin,db,phase=None):
        a,d=self.a,self.d
        meter=read_meter(self.root)
        if meter is None:d.pop('meter',None)
        else:d['meter']=meter
        if phase is not None and phase!=self.phase:
            if self.phase is not None:d.update(status=f'Phase {phase} queued',test='—')
            self.phase=phase
        def log(kind,text,ts=t):
            d['log']=(d['log']+[[max(0,round(ts,1)),kind,text]])[-12:]
        files=readtree(self.root)
        if files!=self.files or 'm' not in d:
            d['m']=inspect_tree(files)
            docs= documentation({p:files[p].splitlines() for p in d['m']['details']['module_lines']})
            d['m'].update(linked_files=docs['linked_files'],
                          comments=docs['py_comments']+docs['web_comments']+docs['function_docs'])
            d['m']['longest_line']=max((len(line) for path in d['m']['details']['module_lines']
                                        for line in files[path].splitlines()),default=0)
            d['files']={p:len(files[p].splitlines()) for p in sorted(files,key=lambda p:('/' in p,p))}
            removed=self.files.keys()-files.keys()
            for p in removed:log('DELETE',p)
            if d['file'] in removed:d.update(file='',code=[],line=1,edits=[])
            changed=[p for p in files if self.files.get(p)!=files[p]]
            changed.sort(key=lambda p:(self.root/p).stat().st_mtime_ns)
            for p in changed:
                old=self.files.get(p,'').splitlines()
                now=files[p].splitlines()
                start=next((i for i in range(min(len(old),len(now))) if old[i]!=now[i]),min(len(old),len(now)))
                offset=max(0,min(start-3,len(now)-23))
                if now and len(now)==1 and 'Pawline | local web application' in now[0]:continue
                d.update(file=p,save=t,code=excerpt(now,offset),line=offset+1,edits=list(range(start+1,min(start+6,len(now)+1))),status='Building',test='—')
                log('WRITE' if p in self.files else 'CREATE',p+'   ·   '+str(len(now))+(' line' if len(now)==1 else ' lines'))
            self.files=files
            db.execute('insert into snapshots values(?,?,?)',(t,a,zlib.compress(json.dumps(files).encode())))
        def new(file,key):
            entries=list(rows(file))
            n=getattr(self,key)
            setattr(self,key,len(entries))
            return entries[n:]
        for row in new(self.root/'.trial/events.jsonl','events'):
            k=row['event']
            at=row['time']-origin
            if k=='ready':d.update(status='Ready');log('READY','Agent connected',at)
            if k=='start':
                if phase is None:self.phase=row['phase']
                d.update(status='In progress',test='—')
                log('START','Phase '+str(row['phase'])+' brief released',at)
            if k=='edit':log('SAVE','Editing checkpoint',at)
            if k=='organize':log('BALIZA',str(row['count'])+' files regrouped and retested' if row['applied'] else 'Folder change declined or rolled back',at)
            if k=='testing':d.update(status='Running tests');log('RUN','Unit tests started',at)
            if k=='tested':
                ok=not row['code'] and row.get('count',0)>0
                d.update(status='Tests passed' if ok else 'Reviewing tests',test=str(row.get('count'))+' OK' if ok else 'Check')
                log('TEST',('Passed' if ok else 'Check required')+' · '+str(row['count'])+' tests reported',at)
            if k=='finish':d.update(status='Submitted');log('DONE','Phase '+str(row['phase'])+' submitted',at)
            if k=='consult':log('BALIZA',row['name']+' requested',at)
            if k in ('PostToolUse','Stop'):
                note=' '.join(str(row.get('note_en') or '').split())
                if note or row.get('response'):log('BALIZA',note or 'Review feedback delivered',at)
        for row in new(RUN/'previews.jsonl','photos'):
            if row['arm']==a and row['ok'] and row.get('file'):
                d['shots'][row['view']]=row['file']
        for row in new(RUN/'scores.jsonl','verdicts'):
            if row['arm']==a:
                score=f"{row['passed']} / {row['total']} checks"
                if self.phase is None or str(row['phase'])==str(self.phase):d['status']=score
                log('JUDGE',score+' · phase '+str(row['phase']))
        if meter and meter.get('status')=='running' and meter.get('pending_chars'):
            try:
                draft=json.loads((RUN/('draft-'+a+'.json')).read_bytes())
                if abs(draft['at']-meter['at'])<2:
                    lines=draft['lines']
                    n=int(draft['count'])
                    return dict(d,draft=True,draft_lines=n,file=draft['name'],save=t,
                                line=max(1,n-len(lines)+1),code=excerpt(lines,0),edits=[])
            except (OSError,ValueError,TypeError,KeyError):
                pass
        return d
def browser(pw):
    b=pw.chromium.launch(channel='msedge',headless=True,args=['--allow-file-access-from-files','--disable-background-timer-throttling'])
    page=b.new_page(viewport=dict(width=1920,height=1080))
    page.on("pageerror",lambda e:print('PAGE',e,flush=True))
    page.goto((LAB/'stage.html').as_uri()+'#render')
    return b,page
def render(page,frame,t,label='RECORDING',mode='auto'):
    page.evaluate("""async ([f,t,root,label,mode])=>{for(let a of ['A','B'])for(let k in f[a].shots)f[a].shots[k]=root+f[a].shots[k];draw(f,t,mode,label);await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))}""",[frame,t,RUN.as_uri()+'/',label,mode])
    return page.screenshot(type='jpeg',quality=89,timeout=6000)
def restore(side,db):
    row=db.execute('select data from snapshots where arm=? order by t desc limit 1',(side.a,)).fetchone()
    if row is None:
        return
    side.files=json.loads(zlib.decompress(row[0]))
    for stamp,state in db.execute('select t,state from frames order by t desc'):
        frame=json.loads(zlib.decompress(state))
        panel=frame[side.a]
        if not panel.get('draft') and panel.get('files')=={p:len(v.splitlines()) for p,v in side.files.items()}:
            side.d=panel
            side.phase=frame['phase']
            break
    if 'm' not in side.d:
        side.files={}
    else:
        measures=inspect_tree(side.files)
        for key in ('graph_nodes','graph_links'):
            side.d['m'][key]=measures[key]
        # Skip events already shown by this frame. Anything recorded during
        # the switch to a new renderer will be read on its first tick.
        gate=side.root/'.trial/go1'
        cutoff=float(gate.read_text())+stamp if gate.is_file() else float('inf')
        for label,path in (('events',side.root/'.trial/events.jsonl'),('verdicts',RUN/'scores.jsonl')):
            entries=list(rows(path))
            cursor=next((i for i,r in enumerate(entries) if r.get('time',0)>cutoff),len(entries))
            setattr(side,label,cursor)
        photos=list(rows(RUN/'previews.jsonl'))
        for event in photos:
            if event['arm']==side.a and event.get('ok'):
                side.d['shots'][event['view']]=event['file']
        side.photos=len(photos)

def show(resume=False):
    global live
    for s in ("TMP","TEMP"):os.environ[s]=str(RUN)
    port=8764
    db=sqlite3.connect(RUN/'timeline.db')
    db.executescript('create table if not exists snapshots(t real,arm text,data blob);create table if not exists frames(t real,state blob);')
    folder=RUN/'film'
    folder.mkdir(exist_ok=True)
    sides=[Side(a,RUN/a) for a in 'AB']
    prev=''
    with sync_playwright() as pw:
        b,page=browser(pw)
        if resume:
            (RUN/'viewer-ready').write_text(str(os.getpid()))
        until=time.monotonic()+45
        while True:
            try:
                server=ThreadingHTTPServer(('127.0.0.1',port),Server)
                break
            except OSError as exc:
                if not resume or time.monotonic()>=until or getattr(exc,'winerror',None)!=10048:
                    raise
                time.sleep(.05)
        if resume:
            for side in sides:
                restore(side,db)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        while not (RUN/'STOP').exists():
            deadline=time.monotonic()+.50
            try:
                gate=RUN/'A/.trial/go1'
                origin=float(gate.read_text()) if gate.exists() else 0
                t=max(0,time.time()-origin) if origin else 0
                phase=int((RUN/'A/.trial/phase').read_text())
                frame={s.a:s.tick(t,origin or time.time(),db,phase) for s in sides}
                frame['phase']=phase
                state=json.dumps(frame,ensure_ascii=True)
                if state!=prev:
                    db.execute('insert into frames values (?,?)',(t,zlib.compress(state.encode())))
                    prev=state
                    db.commit()
                jpeg=render(page,frame,t,'RECORDING' if t else 'STANDBY')
                live=(jpeg,time.time(),{a:frame[a]['meter'] for a in 'AB' if 'meter' in frame[a]})
                if t:
                    path=folder/('%010d.jpg'%round(t*1000))
                    path.write_bytes(jpeg)
                elif not (RUN/'standby.jpg').exists():(RUN/'standby.jpg').write_bytes(jpeg)
            except Exception:
                traceback.print_exc()
                time.sleep(1)
                if not b.is_connected() or page.is_closed():b,page=browser(pw)
            time.sleep(max(0,deadline-time.monotonic()))
        b.close()
    db.close()
    print('Capture stopped',flush=True)
    # Allow playback of the final frame until the operator closes the local viewer.
    for _ in range(900):
        if (RUN/'CLOSE').exists():break
        time.sleep(1)
    server.shutdown()
if __name__=='__main__':
    import sys
    show('--resume' in sys.argv)
