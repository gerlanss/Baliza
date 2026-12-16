"""Validate a completed recording, publish the local player and package only public assets."""
import json
import re
import subprocess
from fractions import Fraction
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

if __package__:
    from . import watch
    from .setup_run import RUN
else:
    import watch
    from setup_run import RUN


def inspect(path):
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_chapters", "-of", "json", str(path)]))
    streams = info["streams"]
    images = [s for s in streams if s["codec_type"]=="video"]
    if len(images)!=1 or (images[0]["width"],images[0]["height"])!=(1920,1080):
        raise ValueError(f"Expected one 1080p track in {path.name}")
    return streams, info.get("chapters",[]), float(images[0]["duration"])


def verify_sound(path, audio_languages, chapters):
    streams, marks, length = inspect(path)
    video=next(s for s in streams if s["codec_type"]=="video")
    if Fraction(video["avg_frame_rate"])!=24:
        raise ValueError(f"Expected the 24 fps edit in {path.name}")
    if len(marks)!=len(chapters) or not chapters or chapters[0][0]!=0:
        raise ValueError(f"Invalid chapter count in {path.name}")
    for mark,(start,title) in zip(marks,chapters):
        if abs(float(mark["start_time"])-start)>.002 or mark["tags"]["title"]!=title:
            raise ValueError(f"Chapter mismatch at {start}")
    for kind,expected in (("audio",audio_languages),("subtitle",["eng","por"])):
        group=[s for s in streams if s["codec_type"]==kind]
        if [s["tags"]["language"] for s in group]!=expected:
            raise ValueError(f"Unexpected {kind} languages in {path.name}")
        for ix,stream in enumerate(group):
            if bool(stream["disposition"]["default"]) != (ix==0 and kind=="audio"):
                raise ValueError(f"Unexpected default {kind} track in {path.name}")
            if kind=="subtitle" and stream["disposition"].get("forced"):
                raise ValueError(f"Forced subtitles in {path.name}")
            if kind=="audio":
                if abs(float(stream["duration"])-length)>.1:
                    raise ValueError("Audio track duration mismatch")
                audio=subprocess.run(["ffmpeg","-nostdin","-xerror","-i",str(path),"-map",f"0:a:{ix}",
                    "-af","volumedetect","-f","null","-"],capture_output=True,check=True)
                level=re.search(rb"mean_volume:\s*(-?[\d.]+) dB",audio.stderr)
                if not level or float(level[1]) < -40:
                    raise ValueError(f"Quiet audio in {path.name}")
                print(path.name,expected[ix],float(level[1]),"dB",len(marks),"chapters")
    return length


def deliver(home):
    master=home/"edit/studio/ready"
    chapters=watch.chapters(master/"chapters-en.txt")
    primary=verify_sound(home/"Pawline-Comparison.mp4",["eng","por"],chapters)
    english=verify_sound(home/"Pawline-English.mp4",["eng"],chapters)
    dubbed=verify_sound(home/"Pawline-Portuguese.mp4",["por"],chapters)
    raw=inspect(home/"Pawline-Real-Time.mp4")[2]
    quick=inspect(home/"Pawline-12x.mp4")[2]
    if not primary==english==dubbed or abs(raw-quick*12)>.1:
        raise ValueError("Duration mismatch")
    print("Duration in seconds",dict(edited=primary,real_time=raw,fast=quick))
    player=watch.main(home)
    assets={player.name:player}
    for file in ("Pawline-Comparison.mp4","Pawline-English.mp4","Pawline-Portuguese.mp4",
                 "Pawline-Real-Time.mp4","Pawline-12x.mp4","Pawline-Replay.html",
                 "Pawline-Report.html","Pawline-Script.md","Pawline-Voice-Credits.txt"):
        assets[file]=home/file
    for lang in ("en","pt"):
        assets[f"Pawline-{lang}.srt"]=master/f"subtitles-{lang}.srt"
    destination=home/"Pawline-Video.zip"
    temp=destination.with_suffix(".partial.zip")
    with ZipFile(temp,"w") as bundle:
        for name,path in assets.items():
            if path.resolve()!=path or not path.stat().st_size:
                raise ValueError(name)
            if path.suffix!=".mp4":
                contents=path.read_bytes()
                if any(p in contents for p in (b"sk-proj-",b"OPENAI_API_KEY",b"pawline-keys.env")):
                    raise ValueError("Non-public content in export")
            bundle.write(path,name,compress_type=ZIP_STORED if path.suffix==".mp4" else ZIP_DEFLATED)
    with ZipFile(temp) as bundle:
        if bundle.testzip() or set(bundle.namelist())!=set(assets):
            raise ValueError("Bundle validation failed")
    temp.replace(destination)
    print(destination.name, destination.stat().st_size, "bytes")


if __name__=="__main__":
    deliver(RUN)
