"""Explicit Python test execution and local, tree-bound test evidence."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import monotonic

from .git_scope import git
from .manifest import confined

EVIDENCE = ".baliza/last-tests.json"
SOURCE_SUFFIXES = {".py",".pyi",".js",".mjs",".cjs",".ts",".tsx",".jsx",".html",".css",
                   ".json",".toml",".yaml",".yml",".sql",".jinja",".jinja2"}
IGNORED_DIRS = {".git",".baliza",".codex",".agents",".venv","venv","__pycache__","node_modules"}
MAX_FILES = 5000
MAX_BYTES = 64*1024*1024
TEST_STATES = {"aprovado","falhou","nao_verificado"}

def read_small(path: Path, limit=4096):
    meta=path.lstat()
    if not stat.S_ISREG(meta.st_mode) or getattr(meta,"st_reparse_tag",0):
        raise ValueError("evidência local deve ser arquivo regular")
    with path.open("rb") as handle:
        raw=handle.read(limit+1)
    if len(raw)>limit:
        raise ValueError("evidência local acima do limite")
    return json.loads(raw)

def write_local_json(path: Path, payload):
    temp=None
    try:
        with NamedTemporaryFile(dir=path.parent,delete=False) as handle:
            temp=Path(handle.name)
            handle.write(json.dumps(payload,ensure_ascii=True,separators=(",",":")).encode())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

def source_paths(root):
    raw=git(root,"ls-files","-z","--cached","--others","--exclude-standard")
    entries={os.fsdecode(item) for item in raw.split(b"\0") if item}
    return sorted(entry for entry in entries if not set(entry.split("/")) & IGNORED_DIRS
                  and Path(entry).suffix.lower() in SOURCE_SUFFIXES)

def workspace_digest(man, entries=None):
    """Fingerprint current versioned and non-ignored source, not Git timestamps."""
    root=man.workspace
    if entries is None:
        entries=source_paths(root)
    h=sha256(man.sha256.encode("ascii"))
    h.update(sys.version.encode("utf-8"))
    h.update(sys.platform.encode("ascii"))
    total=0
    count=0
    for entry in entries:
        p=confined(root,entry)
        h.update(json.dumps(entry,ensure_ascii=True).encode("ascii")+b"\0")
        if not p.exists():
            h.update(b"removed\0")
            continue
        meta=p.stat()
        if not stat.S_ISREG(meta.st_mode):
            raise ValueError("arquivo de teste não regular")
        count+=1
        if count>MAX_FILES or total+meta.st_size>MAX_BYTES:
            raise ValueError("escopo dos testes acima do limite da versão local")
        with p.open("rb") as handle:
            data=handle.read(MAX_BYTES-total+1)
        total+=len(data)
        if total>MAX_BYTES:
            raise ValueError("escopo dos testes acima do limite da versão local")
        h.update(sha256(data).digest())
    return h.hexdigest()

def test_status(man, *, coverage=None):
    if coverage is not None:
        coverage["test_inputs"]=None
    if man.test_directory is None:
        return {"status":"nao_verificado","reason":"sem_comando","configured":False}
    empty={"status":"nao_verificado","configured":True}
    try:
        entries=None
        if coverage is not None:
            entries=source_paths(man.workspace)
            # The manifest participates via man.sha256 even if ignored by Git.
            coverage["test_inputs"]=sorted(set(entries) | {"architecture.json"})
        p=confined(man.workspace,EVIDENCE)
        if not p.exists():
            return {**empty,"reason":"sem_resultado"}
        d=read_small(p)
        if (not isinstance(d,dict) or d.get("schema")!=1 or d.get("status") not in TEST_STATES
            or not re.fullmatch(r"[a-f0-9]{64}",d.get("fingerprint",""))
            or type(d.get("duration_ms")) is not int or d["duration_ms"]<0
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00",d.get("at_utc",""))
            or d.get("reason") not in {None,"timeout","execucao","codigo_mudou","nenhum_teste"}):
            raise ValueError("evidência inválida")
        if d["fingerprint"]!=workspace_digest(man,entries):
            return {**empty,"reason":"resultado_desatualizado"}
        return {**{k:d[k] for k in ("status","reason","duration_ms","at_utc")},"configured":True}
    except (OSError,ValueError,TypeError):
        return {**empty,"reason":"evidencia_invalida"}

RUNNER=(
 "import pathlib,sys,unittest;"
 "root=pathlib.Path.cwd();sys.path.insert(0,str(root));"
 "suite=unittest.defaultTestLoader.discover(sys.argv[1]);"
 "sys.exit(3 if not suite.countTestCases() else "
 "0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1)"
)

def run_tests(man, timeout):
    root=man.workspace
    if man.test_directory is None:
        raise ValueError("declare test_command no architecture.json antes de executar")
    directory=confined(root,man.test_directory)
    if not directory.is_dir():
        raise ValueError("pasta de testes declarada não existe")
    output=confined(root,EVIDENCE)
    output.parent.mkdir(exist_ok=True)
    before=workspace_digest(man)
    start=monotonic()
    state,reason="nao_verificado","execucao"
    # The only execution entry point is the user's explicit CLI action. Stop never calls it.
    try:
        result=subprocess.run([sys.executable,"-I","-B","-c",RUNNER,str(directory)],
                              cwd=root,timeout=timeout,stdin=subprocess.DEVNULL,check=False)
        if result.returncode in (0,1):
            state,reason=("aprovado" if result.returncode==0 else "falhou"),None
        elif result.returncode==3:
            reason="nenhum_teste"
    except subprocess.TimeoutExpired:
        reason="timeout"
    except OSError:
        pass
    try:
        if before!=workspace_digest(man):
            state,reason="nao_verificado","codigo_mudou"
    except (OSError,ValueError):
        state,reason="nao_verificado","codigo_mudou"
    write_local_json(output,{"schema":1,"status":state,"reason":reason,"fingerprint":before,
                             "at_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "duration_ms":round((monotonic()-start)*1000)})
    return test_status(man)
