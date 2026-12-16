"""Reversible local installer. Does not activate trust or edit user settings."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile

from . import (__version__, RUNTIME_FILES, RUNTIME_033, RUNTIME_042, RUNTIME_050,
               RUNTIME_060, RUNTIME_070, RUNTIME_PREVIEW1, RUNTIME_PREVIEW2, RUNTIME_PREVIEW3,
               RUNTIME_090, RUNTIME_100, RUNTIME_101, RUNTIME_102, RUNTIME_103, RUNTIME_104,
               RUNTIME_105, RUNTIME_106, RUNTIME_130, RUNTIME_135, RUNTIME_140)
from .git_scope import git
from .manifest import confined, load
from .hook_runtime import AUDIT, OUTCOMES, CHECK_TIMEOUT

HOOKS=".codex/hooks.json"
STATE=".baliza/install.json"
RUNTIME=".baliza/runtime/baliza"
SKILL=".agents/skills/baliza/SKILL.md"
SCHEMA=1
SOURCES=Path(__file__).parent
FILES=RUNTIME_FILES
PORTABLE_LAYOUTS={"0.8.0-preview.1":RUNTIME_PREVIEW1, "0.8.0-preview.2":RUNTIME_PREVIEW2,
                  "0.8.0-preview.3":RUNTIME_PREVIEW3, "0.9.0":RUNTIME_090, "1.0.0":RUNTIME_100,
                  "1.0.1":RUNTIME_101, "1.0.2":RUNTIME_102, "1.0.3":RUNTIME_103,
                  "1.0.4":RUNTIME_104, "1.0.5":RUNTIME_105, "1.0.6":RUNTIME_106,
                  "1.1.0":RUNTIME_106, "1.1.1":RUNTIME_106, "1.2.0":RUNTIME_106,
                  "1.3.0":RUNTIME_130, "1.3.1":RUNTIME_130, "1.3.2":RUNTIME_130,
                  "1.3.3":RUNTIME_130, "1.3.4":RUNTIME_130, "1.3.5":RUNTIME_135,
                  "1.4.0":RUNTIME_140, __version__:FILES}
SOURCE_SKILL=SOURCES/"resources"/"SKILL.md"
MATCH={"SessionStart":"^startup$|^resume$", "PostToolUse":"^(Bash|apply_patch|Edit|Write)$", "Stop":None}

def digest(blob):
    return sha256(blob).hexdigest()

def encoded(data):
    return (json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode()

def parse(blob):
    def unique(pairs):
        obj={}
        for key,value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key: {key}")
            obj[key]=value
        return obj
    obj=json.loads(blob,object_pairs_hook=unique)
    if not isinstance(obj,dict):
        raise ValueError("configuration must be a JSON object")
    return obj

def safe(root, name):
    result=confined(root,name)
    if result.exists() and not result.is_file():
        raise ValueError(f"expected a regular file: {name}")
    return result

def atomic(path,blob):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as fd:
        fd.write(blob)
        temporary=Path(fd.name)
    try:
        if path.exists():
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)

def config(root):
    file=safe(root,HOOKS)
    raw=file.read_bytes() if file.exists() else None
    obj=parse(raw) if raw is not None else {"hooks":{}}
    events=obj.setdefault("hooks",{})
    if not isinstance(events,dict):
        raise ValueError("the hooks key must be an object")
    for name in MATCH:
        if name in events and not isinstance(events[name],list):
            raise ValueError(f"{name}: expected a list of groups")
    return raw,obj,events

def windows_command(argv, *, stdlib_only=True):
    # Windows hooks may run under cmd.exe or PowerShell. Use a bare launcher
    # and a shell-neutral encoded argv, never interpolate project paths.
    launch = "py -3" if shutil.which("py") else "python"
    packed = base64.b64encode(json.dumps(argv[2:],ensure_ascii=True).encode()).decode()
    payload = f"import base64,json,runpy,sys;sys.argv=json.loads(base64.b64decode('{packed}'));runpy.run_path(sys.argv[0],run_name='__main__')"
    flags = "-B -I -S" if stdlib_only else "-B -I"
    return f'{launch} {flags} -c "{payload}"'

def hook_groups(root,baseline,*,version=__version__,portable=False):
    script=root/RUNTIME/"hook_runtime.py"
    stdlib_only=version=="0.7.0" or version in PORTABLE_LAYOUTS
    groups={}
    for evt,matcher in MATCH.items():
        argv=[sys.executable,"-B",str(script),"--root",str(root),"--base",baseline,"--event",evt]
        if portable:
            argv.append("--portable")
        if os.name=="nt":
            cmd=windows_command(argv,stdlib_only=stdlib_only)
        else:
            if stdlib_only:
                argv[2:2]=["-I","-S"]
            cmd=shlex.join(argv)
        handler={"type":"command","command":cmd,"timeout":12 if evt=="SessionStart" else CHECK_TIMEOUT+5}
        if not stdlib_only and version!="0.6.0":
            handler.update(timeout=12,statusMessage="Baliza · projeto")
        if os.name=="nt":
            handler["commandWindows"]=cmd
        groups[evt]={"hooks":[handler]}
        if matcher:
            groups[evt]["matcher"]=matcher
    return groups

def local_git_root(root):
    actual=Path(os.fsdecode(git(root,"rev-parse","--show-toplevel").strip())).resolve()
    if actual!=root:
        raise ValueError("use --root to point to the repository root")
    if git(root,"rev-parse","--absolute-git-dir").strip()!=git(root,"rev-parse","--path-format=absolute","--git-common-dir").strip():
        raise ValueError("the pilot installs only in a standalone Git clone or copy, not a linked worktree")
    return git(root,"rev-parse","--verify","HEAD").decode().strip()

def read_state(root):
    path=safe(root,STATE)
    if not path.exists():
        return None
    state=parse(path.read_bytes())
    if state.get("schema")!=SCHEMA or state.get("agent")!="codex":
        raise ValueError("incompatible installation record")
    if not re.fullmatch(r"[a-f0-9]{40,64}",state.get("baseline","")):
        raise ValueError("invalid installation baseline")
    layouts=[FILES]
    if state.get("version") in {"0.3.1","0.3.2","0.3.3","0.4.0","0.4.1"}:
        layouts.append(RUNTIME_033)
    if state.get("version") in {"0.4.0","0.4.1","0.4.2"}:
        layouts.append(RUNTIME_042)
    if state.get("version") == "0.5.0":
        layouts.append(RUNTIME_050)
    if state.get("version") == "0.6.0":
        layouts.append(RUNTIME_060)
    if state.get("version") == "0.7.0":
        layouts.append(RUNTIME_070)
    if state.get("version") in PORTABLE_LAYOUTS:
        layouts=[PORTABLE_LAYOUTS[state["version"]]]
    expected=[{SKILL, f"{RUNTIME}/resources/SKILL.md", *(f"{RUNTIME}/{x}" for x in layout)}
              for layout in layouts]
    if state.get("portable") is True and state.get("version") in PORTABLE_LAYOUTS:
        expected=[{f"{RUNTIME}/{x}" for x in layouts[0]}]
    if set(state.get("files",{})) not in expected or set(state.get("groups",{}))!=set(MATCH):
        raise ValueError("incomplete record or unmanaged paths")
    return state

def last_stop(root):
    from .hook_runtime import normalized_stop
    try:
        path=safe(root,AUDIT)
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            raw=handle.read(4097)
        return normalized_stop(parse(raw),history=True) if len(raw)<=4096 else None
    except (OSError,ValueError,TypeError,KeyError):
        return None

def inspect(root,state):
    raw,obj,groups=config(root)
    if not state:
        return {"installed":False,"configuration_present":raw is not None}
    tracked={x:safe(root,x) for x in state["files"]}
    drift=[x for x,p in tracked.items() if not p.exists() or digest(p.read_bytes())!=state["files"][x]]
    mismatches=[evt for evt,group in state["groups"].items() if groups.get(evt,[]).count(group)!=1]
    current_groups=hook_groups(root,state["baseline"],version=state["version"],portable=state.get("portable") is True)
    if current_groups!=state["groups"]:
        mismatches+=["caminho ou interpretador não corresponde mais"]
    return {"installed":True,"version":state["version"],"baseline":state["baseline"],
            "changed_files":drift,"hook_mismatch":mismatches,"last_stop":last_stop(root),
            "codex_in_path":shutil.which("codex") is not None,
            "trust":"não verificada pela CLI; revise o hook no Codex"}

def transaction(root, changes):
    paths={item:safe(root,item) for item in changes}
    old={item:(p.read_bytes() if p.exists() else None) for item,p in paths.items()}
    applied=[]
    try:
        for name,blob in changes.items():
            p=paths[name]
            if blob is None: p.unlink(missing_ok=True)
            else: atomic(p,blob)
            applied.append(name)
    except OSError:
        for name in reversed(applied):
            try:
                if old[name] is None: paths[name].unlink(missing_ok=True)
                else: atomic(paths[name],old[name])
            except OSError:
                pass
        raise

def install(root,apply=False,*,portable=False):
    baseline=local_git_root(root)
    if portable:
        from .portable import validate_root
        validate_root(root)
    else:
        load(root)
    state=read_state(root)
    if state is not None:
        details=inspect(root,state)
        if (details["changed_files"] or details["hook_mismatch"] or state["version"]!=__version__
                or bool(state.get("portable"))!=portable):
            raise ValueError("existing installation changed or has another version; review with doctor before changing it")
        return {"action":"unchanged","agent":"codex","baseline":state["baseline"]}
    inline=safe(root,".codex/config.toml")
    if inline.exists() and re.search(r"(?m)^\s*\[{1,2}\s*hooks(?:\.|\])",inline.read_text(encoding="utf-8")):
        raise ValueError("the project declares hooks in config.toml; use one format per layer and review manually")
    raw,old,events=config(root)
    groups=hook_groups(root,baseline,portable=portable)
    if any(group in events.get(evt,[]) for evt,group in groups.items()):
        raise ValueError("equivalent group has no record; it will not be treated as managed")
    for evt,group in groups.items():
        events.setdefault(evt,[]).append(group)
    hook_blob=encoded(old)
    files={f"{RUNTIME}/{name}":(SOURCES/name).read_bytes() for name in FILES}
    if not portable:
        files[SKILL]=files[f"{RUNTIME}/resources/SKILL.md"]=SOURCE_SKILL.read_bytes()
    for name in files:
        if safe(root,name).exists():
            raise ValueError(f"existing unmanaged file: {name}")
    state={"schema":SCHEMA,"agent":"codex","version":__version__,"baseline":baseline,
           "groups":groups,"files":{k:digest(v) for k,v in files.items()},
           "before_hooks":base64.b64encode(raw).decode() if raw is not None else None,
           "installed_hooks":digest(hook_blob)}
    if portable:
        state["portable"]=True
    if apply:
        if (safe(root,HOOKS).read_bytes() if safe(root,HOOKS).exists() else None)!=raw:
            raise ValueError("hooks.json changed during planning; run again")
        transaction(root,{**files,HOOKS:hook_blob,STATE:encoded(state)})
    return {"action":"installed" if apply else "plan","agent":"codex","files":[*files,HOOKS,STATE],
            "baseline":baseline,"trust":"o Codex precisa de revisão explícita; não concedida pela CLI"}

def remove(root,apply=False):
    state=read_state(root)
    if state is None:
        return {"action":"unchanged","agent":"codex"}
    raw,obj,events=config(root)
    details=inspect(root,state)
    if details["changed_files"] or details["hook_mismatch"]:
        raise ValueError("managed files or groups changed; preserved for review with doctor")
    if raw is not None and digest(raw)==state["installed_hooks"]:
        current=state["before_hooks"]
        replacement=base64.b64decode(current,validate=True) if current is not None else None
    else:
        for evt,group in state["groups"].items():
            events[evt].remove(group)
            if not events[evt]:
                del events[evt]
        replacement=encoded(obj)
    changes={HOOKS:replacement,**{k:None for k in state["files"]},STATE:None}
    if apply:
        transaction(root,changes)
    return {"action":"removed" if apply else "plan-uninstall","agent":"codex","files":list(changes)}
