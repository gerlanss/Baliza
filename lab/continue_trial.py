"""Continue a live, metered trial after the phase-one controller and judge are running.

The initial pair must already have a recorded dispatch. Only known product checks
can request a correction. Exit on unknown costs, an absent controller, STOP or PAUSE.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __package__:
    from . import setup_run
else:
    import setup_run

RUN, LAB = setup_run.RUN, setup_run.LAB


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def stopped():
    return any((RUN / marker).exists() for marker in ("STOP","PAUSE"))


def wait_until(predicate, reason, timeout=3600, child=None):
    end=time.monotonic()+timeout
    while not stopped():
        if predicate():
            return
        if child and child.poll() is not None:
            raise RuntimeError(reason)
        if time.monotonic()>=end:
            raise TimeoutError(reason)
        time.sleep(.8)
    raise InterruptedError


def mark(phase, state):
    print(time.strftime("%H:%M:%S"), "Phase",phase,state,flush=True)
    with (RUN/"progress.jsonl").open("a",encoding="utf8") as log:
        print(json.dumps(dict(at=time.time(),phase=phase,event=state)),file=log)


def launch(script,*args,log,export=False):
    if not export and stopped():
        raise InterruptedError
    env={k:v for k,v in os.environ.items() if 'OPENAI' not in k.upper() and 'API_KEY' not in k.upper()}
    env["PAWLINE_DOCKER"]="1"
    with (RUN/(log+".out")).open("xb") as out, (RUN/(log+".err")).open("xb") as err:
        return subprocess.Popen([sys.executable,"-B","-u","lab/"+script+".py",*map(str,args)],
                                cwd=LAB.parent,stdin=subprocess.DEVNULL,stdout=out,stderr=err,env=env,
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def result(proc,what):
    if proc.wait()!=0:
        if stopped():
            raise InterruptedError
        raise RuntimeError(what)


def no_requests():
    return not any((RUN/(arm+".running")).exists() for arm in "AB")


def ready(phase):
    return all(any(r.get("phase")==phase and r["event"]=="ready"
                   for r in lines(RUN/arm/".trial/events.jsonl")) for arm in "AB")


def complete(phase):
    if not no_requests():
        return False
    for arm in "AB":
        data=load(RUN/("usage-"+arm+".json"))
        if data["hold"] or load(RUN/arm/".trial/meter.json")["status"]!="complete":
            raise RuntimeError("controller did not finish")
        latest=lines(RUN/arm/".trial/events.jsonl")[-1]
        if latest["event"]!="finish" or latest["phase"]!=phase:
            raise RuntimeError("submission not recorded")
    return True


def latest_scores(phase):
    return {row["arm"]:row for row in lines(RUN/"scores.jsonl") if row["phase"]==phase}


def failed_requirements(api, browser):
    # Include only static check names and the judge's own data-free API diagnostics.
    # Never forward page content, browser errors or another participant's source.
    items=[]
    for suite in [api,browser]:
        if not suite["total"] or len(suite["checks"])!=suite["total"]:
            raise RuntimeError("incomplete results")
        if suite["passed"] != sum(c["ok"] is True for c in suite["checks"]):
            raise RuntimeError("inconsistent results")
        for check in suite["checks"]:
            if check["ok"] or check.get("detail","").startswith("Blocked by"):
                continue
            name=check["name"]
            if suite is api and check["detail"]:
                name+=" (" + check["detail"][:180] + ")"
            items.append(name)
    return items


def correct(phase, defects, number):
    arms="".join(a for a in "AB" if defects.get(a))
    if number>3 or not arms:
        raise RuntimeError("review required")
    for a in arms:
        path=RUN/("feedback-"+a+".txt")
        if path.exists():
            raise RuntimeError("previous feedback still present")
        path.write_text("These product requirements did not pass independent checks. "
                        "Resolve them while retaining the rest of the product. Submit with @@FINISH.\n"+
                        "\n".join("- "+item for item in defects[a]),encoding="utf8")
    mark(phase,"product corrections "+arms)
    label=f"{phase}-repair-{number}"
    result(launch("api_run","resume",phase,arms,log="api"+label),"correction")
    for a in arms:
        (RUN/("feedback-"+a+".txt")).rename(RUN/(label+"-"+a+".txt"))
    if not complete(phase):
        raise RuntimeError("unfinished correction")
    args=[] if arms=="AB" else ["--arm",arms]
    api=launch("checkpoint",phase,*args,log="check-"+label)
    ui=launch("ui_check",phase,log="ui-"+label)
    result(api,"product checks")
    result(ui,"browser checks")


def validate(phase):
    for attempt in range(4):
        scores=latest_scores(phase)
        ui=load(RUN/"ui"/str(phase)/"report.json")
        failures={a:failed_requirements(load(RUN/scores[a]["file"]),ui[a]) for a in "AB"}
        if not any(failures.values()):
            mark(phase,"checking saved releases")
            proc=launch("seal",phase,log=f"seal-{phase}-{attempt}")
            if proc.wait()==0:
                mark(phase,"verified")
                return
            migration=RUN/f"migration-{phase}.json"
            if not migration.exists():
                raise RuntimeError("release verification")
            data=load(migration)
            failures={a:["Keep the original records through all upgrades. "+data[a]["reason"]]
                      for a in "AB" if not data[a]["pass"]}
        correct(phase,failures,attempt+1)


def render():
    for name in ("film","report","replay","director"):
        args=["quick"] if name=="film" else []
        result(launch(name,*args,log="export-"+name,export=True),"export "+name)
    for title in ("Real-Time","12x","Comparison"):
        video=RUN/("Pawline-"+title+".mp4")
        info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
                        "format=duration:stream=codec_type,width,height","-of","json",str(video)]))
        if float(info["format"]["duration"])<1 or not any(
                s["codec_type"]=="video" and (s["width"],s["height"])==(1920,1080) for s in info["streams"]):
            raise ValueError("invalid video")
        if title=="Comparison" and not any(s["codec_type"]=="audio" for s in info["streams"]):
            raise ValueError("missing narration")
    mark(4,"exports verified")


def main():
    if stopped() or not any(load(p).get("status")=="released" for p in RUN.glob("start-1-start-*.json")):
        raise RuntimeError("expected a running first phase")
    (RUN/"sequence.lock").touch(exist_ok=False)
    phase=1
    try:
        mark(phase,"tracking")
        wait_until(lambda:complete(phase),"first submission")
        wait_until(lambda:len(latest_scores(1))==2 and (RUN/"ui/1/report.json").exists(),
                   "first evaluation",timeout=720)
        validate(phase)
        for phase in (2,3,4):
            if stopped():
                raise InterruptedError
            if not no_requests() or any((RUN/arm/".trial"/f"go{phase}").exists() for arm in "AB"):
                raise RuntimeError("phase already launched")
            if any(not (RUN/f"phase-{phase-1}-{a}.zip").exists() for a in "AB"):
                raise RuntimeError("no verified predecessor")
            setup_run.phase(phase)
            agents=launch("api_run","start",phase,"AB",log=f"api{phase}")
            wait_until(lambda:ready(phase),"paired readiness",timeout=120,child=agents)
            setup_run.go(phase)
            mark(phase,"paired start")
            result(agents,"generation")
            if not complete(phase):
                raise RuntimeError("unfinished phase")
            mark(phase,"evaluating")
            result(launch("barrier",phase,log=f"check-{phase}"),"evaluation")
            validate(phase)
        if stopped():
            raise InterruptedError
        mark(4,"recording complete")
        (RUN/"STOP").touch(exist_ok=False)
        end=time.monotonic()+180
        while not (RUN/"Pawline-Real-Time.mp4").exists():
            if time.monotonic()>end:
                raise TimeoutError("recording")
            time.sleep(1)
        render()
    except InterruptedError:
        mark(phase,"stopped")
    except Exception:
        mark(phase,"operator review")
        raise
    finally:
        (RUN/"sequence.lock").unlink(missing_ok=True)


if __name__=="__main__":
    main()
