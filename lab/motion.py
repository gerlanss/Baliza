"""Rebuild the English-first animated edit using measured audio and archived screenshots."""
import bisect
import json
import shutil
import zipfile
from pathlib import Path

if __package__:
    from . import film,report,voice_split
    from .setup_run import LAB, RUN
    from .studio_settings import setting
    from .pawline_script import SCENES
else:
    import film,report,voice_split
    from setup_run import LAB, RUN
    from studio_settings import setting
    from pawline_script import SCENES

HOME=RUN/"edit/studio"
COMPOSITION=HOME/"composition"
FPS=24
TITLES=[scene[0] for scene in SCENES]


def voices(language):
    intro="English" if language=="en" else "Portuguese"
    speech=[voice_split.split(HOME/f"Opening-{intro}.mp3",1)[0],*voice_split.split(HOME/f"{language}-main.mp3",len(SCENES)-1)]
    if language=="en" and (HOME/"en-clarity.mp3").exists():
        speech[12],speech[17]=voice_split.split(HOME/"en-clarity.mp3",2)
    return speech


def cues(segments):
    cursor=0
    spans=[]
    for (key,heading,*_),segment in zip(SCENES,segments):
        duration=len(segment)/48000
        pause={"cold":.95,"alert":1.2,"code":1.16,"migration":1.1,"price":1.28,"curve":1.27,"close":2.4}.get(key,.95)
        length=round((duration+pause)*FPS)
        spans.append(dict(id=key,name=heading,start=cursor/FPS,end=(cursor+length)/FPS,
                          frames=length,voice=duration,inset=.36))
        cursor+=length
    return spans


def get_shots(dest):
    dest.mkdir(parents=True,exist_ok=True)
    rows,warnings=report.collect(RUN)
    usage,errors=report.api_usage(RUN)
    if warnings or errors or not report.confirmed_boundary_change(RUN):
        raise ValueError(warnings+errors or ["Unverified boundary change"])
    for arm,expected in zip("AB",[(2533,317,22,4673619,1401146550),(111,125,17,2570324,787354450)]):
        r=rows[4,arm]
        bill=usage[0,arm]["development"]
        if (r["churn"],r["function"],r["tests"],bill["total"],bill["cost"])!=expected:
            raise ValueError("This composition describes the archived Pawline releases only.")
        for phase,views in ((1,("dashboard","schedule","sales","stock")),(2,("sales","stock")),(3,("reports",)),(4,("stock",))):
            detail=report.load(RUN/f"ui/{phase}/report.json")[arm]["checks"]
            for view in views:
                key=f"{arm}/desktop-{view}-"
                shot=next(d["detail"] for d in detail if d["ok"] and str(d.get("detail","")).startswith(key))
                shutil.copyfile(RUN/"ui"/str(phase)/shot,dest/f"{arm}{phase}-{view}.jpg")
        preview=next(s for s in reversed(report.load(RUN/"previews.jsonl",lines=True))
                     if s["arm"]==arm and s["view"]=="login" and s["ok"])
        shutil.copyfile(RUN/preview['file'],dest/f"{arm}-login.jpg")
    with zipfile.ZipFile(RUN/"phase-1-B.zip") as z:
        (dest/"dog.png").write_bytes(z.read("web/dog.png"))
        code=z.read("tests/test_app.py").decode().splitlines()
    with zipfile.ZipFile(RUN/"phase-3-B.zip") as z:
        links=z.read("app.py").decode().splitlines()[0]
    stamp=report.load(RUN/"boundary-effect.json")
    t,paths=film.frames()
    def frame(s,name):
        p=paths[max(0,bisect.bisect_right(t,int(1000*s))-1)]
        shutil.copyfile(p,dest/(name+".jpg"))
    # Sample the measured clock, including the alert, then the first subsequent edit.
    for j in range(25):
        frame(stamp["alert_s"]-1.35+j*.5,f"event{j}")
    for j in range(48):
        frame(134+j*(913/47),f"build{j}")
    origin=float((RUN/"A/.trial/go1").read_text())
    at=max(rows[4,s]["start"]+rows[4,s]["initial"] for s in "AB")-origin+8
    frame(at,"graph")
    return dict(code=[(n,code[n-1].strip()) for n in [153,158,165,173,175]],links=links)


def make(spans,folder=COMPOSITION,proof=False):
    folder.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(setting("PAWLINE_GSAP"),folder/"gsap.min.js")
    data=get_shots(folder/"media") if not proof else {}
    data["spans"]=spans
    src=(LAB/"motion.html").read_text("utf8")
    scripts=[(LAB/name).read_text("utf8") for name in ("detail.js","chapter.js","motion.js")]
    if (LAB/"curve.js").exists():
        scripts.insert(0,(LAB/"curve.js").read_text("utf8"))
    (folder/"index.html").write_text(src.replace("__SCRIPT__","\n".join(scripts))
          .replace("__DATA__",json.dumps(data,ensure_ascii=False).replace("<",r"\u003c"))
          .replace("__TIME__",str(spans[-1]["end"])).replace("__FPS__",str(FPS)),encoding="utf8")
    return folder


def script(stamps):
    cards=["# Baliza Lab · Pawline","English narration · A without Baliza · B with Baliza 1.0.6"]
    for mark,(_,heading,text,_) in zip(stamps,SCENES):
        key=int(mark['start'])
        cards.extend([f"## {key//60:02}:{key%60:02} · {heading}",text])
    (RUN/'Pawline-Script.md').write_text("\n\n".join(cards)+"\n",encoding='utf8')


if __name__=="__main__":
    import sys
    if "--proof" in sys.argv:
        opening=voice_split.split(HOME/"Opening-English.mp3",1)
        print(make(cues(opening),HOME/"opening",True))
    else:
        spans=cues(voices("en"))
        script(spans)
        (HOME/"english-timing.json").write_text(json.dumps(spans,indent=2),encoding="utf8")
        print(make(spans),spans[-1]["end"])
