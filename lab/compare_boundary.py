"""Compare recorded tests on identical copies of the code at the stock reminder."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import zlib

import probes
from setup_run import RUN


def compare():
    if os.environ.get("PAWLINE_DOCKER") != "1":
        raise RuntimeError("This experiment requires Docker")
    trial = RUN / "B/.trial"
    origin = float((trial / "go1").read_text())
    events = [json.loads(row) for row in (trial / "events.jsonl").read_text().splitlines()]
    signal = next(e for e in events if e["phase"] == 1 and e["event"] == "Stop"
                  and "adjust stock to zero" in e.get("note_en", ""))
    alert = signal["time"] - origin
    db = sqlite3.connect((RUN/"timeline.db").as_uri()+"?mode=ro",uri=True)
    try:
        before, after = [
            db.execute(f"select t,data from snapshots where arm='B' and t {op} ? order by t {order} limit 1",
                       (alert,)).fetchone() for op,order in [("<","desc"),(">","asc")]]
    finally:
        db.close()
    def tree(record):
        return {Path(p):v.encode() for p,v in json.loads(zlib.decompress(record[1])).items()}
    old, new = tree(before), tree(after)
    # The timeline stores only text. Restore unchanged assets needed by HTTP checks.
    for path in (RUN/"B").rglob("*.png"):
        rel=path.relative_to(RUN/"B")
        if (any(x.startswith(".") for x in rel.parts) or path.stat().st_mtime>origin+before[0]
                or path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1):
            continue
        old[rel]=new[rel]=path.read_bytes()
    change = {p for p in old.keys() | new.keys() if old.get(p) != new.get(p)}
    if not change or not all(p.parts[0]=="tests" for p in change):
        raise ValueError("Expected changes in tests alone")
    sites = list(probes.find_sites(old))
    results = {"alert_s":alert, "before_s":before[0], "after_s":after[0],
               "changed":sorted(p.as_posix() for p in change)}
    def run(files):
        result={"original":probes.unit(files)}
        if result["original"]=="passed":
            for name,path,_,data,_,_ in sites:
                result[name]=probes.unit(files|{path:data})
        return result
    with ThreadPoolExecutor(2) as pool:
        results["before"],results["after"]=pool.map(run,[old,new])
    print(results,flush=True)
    (RUN/"boundary-effect.json").write_text(json.dumps(results,indent=2),encoding="utf8")


if __name__=="__main__":
    compare()
