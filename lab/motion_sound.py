"""Mix the approved tracks against the fixed English edit. No voice or video generation."""
import json
import subprocess
import sys
if __package__:
    from . import motion,motion_audio,feature,motion_captions,dub_edit
else:
    import motion,motion_audio,feature,motion_captions,dub_edit

HOME=motion.HOME
RUN=motion.RUN
MASTER=HOME/"ready"
PICTURE=HOME/"video.mp4"
FPS=motion.FPS


def mix(lang):
    segments=motion.voices(lang)
    spans=json.loads((HOME/"english-timing.json").read_bytes())
    if lang=="en" and spans!=motion.cues(segments):
        raise ValueError("Rebuild the edit from the current English voice.")
    if lang=="pt" and spans!=json.loads((HOME/"picture-lock.json").read_bytes()):
        raise ValueError("Keep the English picture locked.")
    sync=HOME/f"{lang}-sync.json"
    timing=json.loads(sync.read_bytes()) if sync.exists() else {}
    if lang=="pt":
        spans,segments,timing=dub_edit.place(spans,segments,timing)
    stamps=motion_audio.mix(MASTER,spans,segments,lang)
    (MASTER/f"speech-{lang}.json").write_text(json.dumps(stamps),encoding="utf8")
    captions(lang,spans,stamps,segments,timing)
    print(lang,len(segments),"scenes",spans[-1]["end"],"seconds")


def captions(lang,spans,stamps,segments,timing):
    meta=[";FFMETADATA1"]
    subs=[]
    for k,(span,(at,duration),scene) in enumerate(zip(spans,stamps,motion.SCENES,strict=True)):
        meta+=["[CHAPTER]",f"TIMEBASE=1/{FPS}",f"START={round(span['start']*FPS)}",
               f"END={round(span['end']*FPS)}",f"title={span['name']}"]
        words=scene[2 if lang=="en" else 3]
        measure=timing.get(span["id"],[])
        subs.extend(motion_captions.cues(words,measure,at,duration,len(segments[k])/motion_audio.RATE))
    if lang=="en":
        (MASTER/"chapters-en.txt").write_text("\n".join(meta)+"\n",encoding="utf8")
    with (MASTER/f"subtitles-{lang}.srt").open("w",encoding="utf8") as f:
        for n,(a,b,line) in enumerate(subs,1):
            print(f"{n}\n{feature.timestamp(a)} --> {feature.timestamp(b)}\n{line}\n",file=f)


def credits():
    entries=[
        ("en-open","English opening"),
        ("en-main","English main narration"),
        ("en-clarity","English retakes for chapters 13 and 18"),
        ("pt-open","Brazilian Portuguese opening"),
        ("pt-main","Brazilian Portuguese main narration"),
    ]
    lines=[
        "BALIZA LAB    /    PAWLINE",
        "Two agents, one brief",
        "",
        "Original narration and picture",
        "English · Roberta · synthetic voice",
        "",
        "Dub",
        "Brazilian Portuguese · Roberta · synthetic voice",
        "",
        "Local production",
        "Voice synthesis with ComfyUI Studio · natural preset · hi-fi voice profile",
        "10 inference steps per segment. The Studio job step count below counts segments.",
        "Original score generated locally for the scene timings.",
        "Graphics and recorded footage edited in HyperFrames at 1920 × 1080, 24 fps.",
        "The English performance set the cut. The dub follows the same picture.",
        "Caption text follows the scripts. Local speech recognition provided word timings.",
        "",
        "Voice session log",
    ]
    for tag,title in entries:
        record=json.loads((HOME/f"{tag}-status-result.json").read_bytes())
        if record["state"]!="concluido" or record["steps"]!=record["audio_profile"]["segments"]:
            raise ValueError(f"Incomplete voice session {tag}")
        lines+=[title,f"    {record['used_summary']}  ·  Studio steps {record['steps']}  ·  seed {record['seed']}"]
    (MASTER/"Pawline-Voice-Credits.txt").write_text("\n".join(lines)+"\n",encoding="utf8")


def mux(name,audios,subtitles):
    args=["ffmpeg","-nostdin","-y","-v","error","-i",str(PICTURE)]
    maps=["-map","0:v:0"]
    labels=[]
    position=1
    for kind,tracks in [('a',audios),('s',subtitles)]:
        for ix,lang in enumerate(tracks):
            target=f"mix-{lang}.wav" if kind=="a" else f"subtitles-{lang}.srt"
            args+=["-i",str(MASTER/target)]
            maps+=["-map",f"{position}:{kind}:0"]
            position+=1
            code,label={"en":("eng","English"),"pt":("por","Portuguese (Brazil)")}[lang]
            key=f"-metadata:s:{kind}:{ix}"
            labels += [key,"language="+code,key,"handler_name="+label,
                f"-disposition:{kind}:{ix}","default" if ix==0 and kind=="a" else "0"]
    dest=MASTER/f"Pawline-{name}.mp4"
    temp=dest.with_suffix(".partial.mp4")
    args+=["-i",str(MASTER/"chapters-en.txt"),*maps,"-map_metadata",str(position),"-map_chapters",str(position),
           "-metadata","title=Baliza Lab | Two agents, one brief","-c:v","copy",
           "-c:a","aac","-ar","48000","-b:a","192k","-c:s","mov_text",*labels,
           "-movflags","+faststart",str(temp)]
    subprocess.run(args,check=True)
    feature.optional_subtitles(temp)
    temp.replace(dest)
    print(dest.name,dest.stat().st_size)


if __name__=="__main__":
    task=sys.argv[1]
    if task in ("en","pt"):
        mix(task)
    elif task=="preview":
        mux("English",["en"],["en"])
    elif task=="package":
        if (HOME/"english-timing.json").read_bytes()!=(HOME/"picture-lock.json").read_bytes():
            raise ValueError("The English and dub picture timings must match")
        credits()
        mux("Comparison",["en","pt"],["en","pt"])
        mux("English",["en"],["en","pt"])
        mux("Portuguese",["pt"],["en","pt"])
    else:
        raise ValueError(task)
