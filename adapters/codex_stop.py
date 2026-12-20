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
            return {"decision":"block","reason":"Could not verify the pilot manifest. Run the check command and resolve the error before finishing."}
        rows=json.loads(p.stdout)["findings"]
        reasons=[f"{x['rule']} {x['path']}: {x['note']}" for x in rows if x["severity"]=="erro"]
        if reasons:
            return {"decision":"block","reason":"Check the architecture before finishing:\n"+"\n".join(reasons[:6])}
    except (OSError,subprocess.TimeoutExpired,ValueError,KeyError):
        return {"systemMessage":"Automatic checking is unavailable. Do not treat this as architecture approval."}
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
