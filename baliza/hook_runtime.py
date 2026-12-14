"""Codex project hook. Never executes a tool payload or reads a transcript."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

EVENTS={"SessionStart", "PostToolUse", "Stop"}
ROOT_SCRIPT=Path(__file__).resolve()
SAFE_SHA=re.compile(r"[a-f0-9]{40,64}\Z")

def report(root, baseline):
    proc=subprocess.run(
        [sys.executable, "-B", "-I", "-c",
         "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('baliza',run_name='__main__')",
         str(ROOT_SCRIPT.parents[1]), "--root", str(root), "check", "--base", baseline, "--json"],
        cwd=ROOT_SCRIPT.parents[1], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", timeout=8,
    )
    if proc.returncode not in (0,1):
        return None
    data=json.loads(proc.stdout)
    return [row for row in data["findings"] if row["severity"]=="erro"]

def feedback(kind, msg, *, unavailable=False):
    if kind=="Stop":
        return {"systemMessage":msg} if unavailable else {"decision":"block","reason":msg}
    if kind=="PostToolUse":
        return {"hookSpecificOutput":{"hookEventName":kind,"additionalContext":msg}}
    return {}

def event_result(root, baseline, expected, event):
    if event.get("hook_event_name")!=expected or not SAFE_SHA.fullmatch(baseline):
        return {}
    cwd=event.get("cwd")
    if not isinstance(cwd,str) or not Path(cwd).resolve().is_relative_to(root):
        return {}
    if expected=="SessionStart":
        return {"hookSpecificOutput":{"hookEventName":expected,"additionalContext":
            "Projeto com arquitetura declarada. Use a skill baliza antes de alterar fronteiras. "
            "Consulte explain e preserve os testes. O hook dá feedback; o check final da CI continua necessário."}}
    if expected=="Stop" and event.get("stop_hook_active"):
        return {}
    try:
        errors=report(root,baseline)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        errors=None
    if errors is None:
        return feedback(expected,"Baliza não concluiu a checagem. Execute o check com o mesmo baseline; não declare verde.",unavailable=True)
    if not errors:
        return {}
    # Strip newlines from paths imported from Git and cap output. Never include source or payload.
    lines=[f"[{x['rule']}] {x['path']}: {x['note']}".replace("\r"," ").replace("\n"," ")[:260] for x in errors[:5]]
    text="Baliza: corrija os achados abaixo sem desfazer alterações de terceiros.\n"+"\n".join(lines)
    if len(errors)>5:
        text+=f"\nMais {len(errors)-5}; rode o check para a lista completa."
    return feedback(expected,text)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--base",required=True)
    p.add_argument("--event",choices=sorted(EVENTS),required=True)
    cfg=p.parse_args()
    root=cfg.root.resolve()
    raw=sys.stdin.buffer.read(512*1024+1)
    try:
        event=json.loads(raw) if len(raw)<=512*1024 else None
        out=event_result(root,cfg.base,cfg.event,event) if isinstance(event,dict) else {}
    except (OSError,ValueError,KeyError,TypeError):
        out={}
    print(json.dumps(out,ensure_ascii=True))

if __name__=="__main__":
    main()
