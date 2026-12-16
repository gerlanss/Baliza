"""Reproducible independent workspaces. No edits to either app after setup."""
import sys,subprocess,os,hashlib,json,time,shutil
from pathlib import Path
LAB=Path(__file__).resolve().parent
BASE=LAB.parent
RUN=BASE/'build/Pawline-Terra-61-API'
def git(r,*args):
    return subprocess.check_output(['git','-C',str(r),'-c','core.hooksPath=none','-c','core.autocrlf=false','-c','user.name=Lab','-c','user.email=lab@example.invalid','-c','commit.gpgsign=false',*args]).decode().strip()
def bz(r,*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','baliza','--root',str(r),*args],cwd=BASE))
def setup():
    RUN.mkdir(parents=True,exist_ok=False)
    report={}
    for arm in 'AB':
        r=RUN/arm
        r.mkdir()
        (r/'.trial').mkdir()
        shutil.copyfile(LAB/'entrant.py',r/'.trial/run.py')
        (r/'app.py').write_text('"""Pawline | local web application."""\n',encoding='utf8')
        (r/'.gitignore').write_text('.trial/\n.baliza/\n.codex/\n.agents/\n*.db*\n*.sqlite*\n__pycache__/\n',encoding='utf8')
        git(r,'init','-q','--template=')
        git(r,'add','.')
        git(r,'commit','-qm','Pawline | identical starting point')
        report[arm]=git(r,'rev-parse','HEAD^{tree}')
    assert report['A']==report['B']
    b=RUN/'B'
    t=time.time()
    assert bz(b,'preference','--answer','Sim')['status']=='yes'
    report['integration']=bz(b,'integrate','--auto','--apply')
    git(b,'add','.')
    git(b,'commit','--allow-empty','-qm','Enable Baliza 1.0.6')
    report['install']=bz(b,'--portable','install','--apply')['action']
    report['version']=bz(b,'doctor')['version']
    assert report['version']=='1.0.6'
    report['setup_seconds']=round(time.time()-t,3)
    report['model']='gpt-6.1-terra'
    report['reasoning']='xhigh'
    report['brief_sha256']=hashlib.sha256((LAB/'brief.md').read_bytes()).hexdigest()
    (RUN/'setup.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(report)
def phase(n):
    full=(LAB/'brief.md').read_text(encoding='utf8').split('## Phase ')
    text='## Phase '.join(full[:n+1])
    for a in 'AB':
        p=RUN/a/'.trial'
        (p/'phase').write_text(str(n))
        (p/'task.md').write_text(text,encoding='utf8')
    print(n,len(text))
def go(n):
    t=time.time()+2
    for a in 'AB':
        p=RUN/a/'.trial'/('go'+str(n))
        assert not p.exists()
        p.write_text(str(t))
    print(t)
if __name__=="__main__":
    if sys.argv[1]=='init':
        setup()
        phase(1)
    elif sys.argv[1]=='phase':phase(int(sys.argv[2]))
    elif sys.argv[1]=='go':go(int(sys.argv[2]))
