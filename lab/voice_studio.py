"""Prepare and track local Studio speech, resuming a request by its recorded id."""
import json
from pathlib import Path
import shutil
import subprocess
import time
if __package__:
    from .setup_run import RUN
    from .studio_settings import setting
    from .pawline_script import SCENES, spoken
else:
    from setup_run import RUN
    from studio_settings import setting
    from pawline_script import SCENES, spoken

HOME=RUN/'edit/studio'


def write(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf8")


def request(name,path):
    res=subprocess.run(["node",setting("PAWLINE_STUDIO_CLIENT"),"--studio",name,str(path)],capture_output=True,timeout=240)
    if res.returncode:
        raise RuntimeError((res.stderr or res.stdout).decode("utf8","replace")[:300])
    return json.loads(json.loads(res.stdout)["content"][0]["text"])["resultado"]


def synthesize(lang,indices,suffix='main',version='01'):
    name=lang+"-"+suffix
    req=dict(request_id=f"pawline-studio-20261215-{name}-{version}",
             title="Pawline documentary "+name,voice=setting("PAWLINE_VOICE_"+lang.upper()),preset="natural",
             text="\n\n".join(spoken(i,lang) for i in indices))
    path=HOME/f"{name}.json"
    if path.exists() and json.loads(path.read_bytes())!=req:
        raise RuntimeError("Use a new name for a changed script")
    (HOME/f"{name}-original.txt").write_text("\n\n".join(SCENES[i][2 if lang=="en" else 3] for i in indices),encoding="utf8")
    (HOME/f"{name}-prepared.txt").write_text(req["text"],encoding="utf8")
    write(path,req)
    receipt=HOME/f"{name}-result.json"
    if receipt.exists():
        job=json.loads(receipt.read_bytes())
    else:
        job=request("studio_create_narration",path)
        write(receipt,job)
    state=HOME/f"{name}-status.json"
    write(state,dict(job_id=job["job_id"],wait_seconds=20))
    print(name,job["job_id"],flush=True)
    while job.get("state") not in ("concluido","erro","cancelado","interrompido","historico_indisponivel"):
        try:
            job=request("studio_job",state)
        except (RuntimeError,subprocess.TimeoutExpired):
            time.sleep(4)
            continue
        write(HOME/f"{name}-status-result.json",job)
        print(time.strftime("%H:%M:%S"),name,job["state"],str(job.get("progress",{}))[:160],flush=True)
    if job["state"]!="concluido":
        raise RuntimeError(job.get('error') or job["state"])
    src=Path(job["outputs"][0]["path"])
    if src.suffix.lower()!=".mp3":
        raise ValueError(src)
    shutil.copyfile(src,HOME/f"{name}.mp3")
    print("Finished",name,job["seed"],job['steps'],flush=True)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("language",choices=["en","pt"])
    lang=parser.parse_args().language
    HOME.mkdir(exist_ok=True,parents=True)
    if lang=="pt" and not (HOME/"picture-lock.json").is_file():
        raise SystemExit("Finish the English picture edit before recording the dub.")
    synthesize(lang,list(range(1,len(SCENES))))
