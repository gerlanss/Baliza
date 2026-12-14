"""Optional Codex Stop advisory/continuation hook for the disposable experiment."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

def check(root: Path):
    code=Path(__file__).resolve().parents[1]
    return subprocess.run(
        [sys.executable,"-m","baliza","--root",str(root),"check","--json"],
        cwd=code,capture_output=True,text=True,timeout=8,
    )

def result(root: Path, event: dict) -> dict:
    if not isinstance(event,dict) or event.get("hook_event_name")!="Stop" or not isinstance(event.get("cwd"),str):
        return {}
    if not Path(event["cwd"]).resolve().is_relative_to(root):
        return {}
    if event.get("stop_hook_active"):
        return {}  # No retry loop; CI continues rejecting failing changes.
    try:
        p=check(root)
        if p.returncode==0:
            return {}
        if p.returncode==2:
            return {"decision":"block","reason":"Não consegui verificar o manifesto do piloto. Rode o comando de checagem e resolva o erro antes de concluir."}
        rows=json.loads(p.stdout)["findings"]
        reasons=[f"{x['rule']} {x['path']}: {x['note']}" for x in rows if x["severity"]=="erro"]
        if reasons:
            return {"decision":"block","reason":"Cheque a arquitetura antes de concluir:\n"+"\n".join(reasons[:6])}
    except (OSError,subprocess.TimeoutExpired,ValueError,KeyError):
        return {"systemMessage":"Checagem automática indisponível; não trate isso como aprovação da arquitetura."}
    return {}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=Path,required=True)
    a=ap.parse_args()
    try:
        ev=json.load(sys.stdin)
    except ValueError:
        ev={}
    print(json.dumps(result(a.root.resolve(),ev),ensure_ascii=False))

if __name__=="__main__":
    main()
