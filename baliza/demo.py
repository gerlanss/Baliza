"""Create a disposable sample checkout, without editing a user project."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import mkdtemp

from .install import install, inspect, read_state

def create():
    here=Path(__file__).resolve().parents[1]
    source=here/"example"
    if not (source/"architecture.json").is_file():
        raise ValueError("rode demo a partir do ZIP desempacotado, não do runtime copiado")
    tmp=Path(mkdtemp(prefix="baliza-demo-")).resolve()
    root=tmp/"projeto"
    empty=tmp/"empty-git-template"
    empty.mkdir()
    shutil.copytree(source,root,ignore=shutil.ignore_patterns("__pycache__"))
    def git(*args):
        result=subprocess.run(["git","-c",f"core.hooksPath={empty}","-c","commit.gpgsign=false","-C",str(root),*args],
            capture_output=True,text=True,env={**os.environ,"GIT_TERMINAL_PROMPT":"0"})
        if result.returncode:
            raise ValueError(f"Git falhou no checkout descartável: {result.stderr.strip()[:300]}")
    git("init","-q","--template="+str(empty))
    git("add","--","architecture.json","AGENTS.md","orders","payments","tests")
    git("-c","user.name=Fixture Baliza","-c","user.email=fixture@example.invalid","commit","-qm","Baseline descartável")
    prepared=install(root,apply=True)
    doctor=inspect(root,read_state(root))
    return {"directory":str(root),"baseline":prepared["baseline"],"doctor":doctor,
            "next":"Abra só esse projeto no Codex, revise os hooks locais no /hooks e confie apenas se eles corresponderem ao pacote."}
