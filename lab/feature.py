"""Render matched Portuguese and English edits from the same verified recording."""
import bisect
from contextlib import ExitStack
import math
import mmap
import re
import subprocess
import textwrap
import wave

if __package__:
    from . import director, report, film, episode
    from .pt_br import translate
    from .voice_tracks import narrate
    from .setup_run import LAB, RUN
else:
    import director, report, film, episode
    from pt_br import translate
    from voice_tracks import narrate
    from setup_run import LAB, RUN

FPS, RATE = 4, 22050
LANGS = ("pt", "en")
LABELS = {"pt": ("por", "Português (Brasil)"), "en": ("eng", "English")}
OUT = RUN / "edit"
START = 0.32


def proof(rows):
    """Only describe the score change verified against the original frozen code."""
    return (report.confirmed_boundary_change(RUN)
            and all((rows.get((1, s), {}).get("final"),rows.get((1, s), {}).get("browser"))
                    ==("31 / 31", "19 / 19") for s in "AB")
            and [[rows.get((1, a), {}).get(key) for key in report.PROBES] for a in "AB"] ==
            [["1 / 1", "0 / 1", "0 / 1"], ["1 / 1", "1 / 1", "1 / 1"]])


def story(rows, times, paths, sample=False):
    yield from episode.cut(paired_scenes(rows,times,paths,sample), rows,times,paths)


def paired_scenes(rows, times, paths, sample=False):
    has_proof = proof(rows)
    if has_proof:
        yield {
            "pt": ("O resultado  /  Primeira entrega", "Três defeitos. Quem percebeu?",
                   "Os dois sistemas passaram nas mesmas cinquenta verificações. Quando introduzimos três defeitos em cópias, os testes do lado A pegaram um. Os do lado B pegaram os três. O que mudou?",
                   [["Defeitos detectados pelos testes", "1 / 3", "3 / 3"]], None),
            "en": ("The result  /  First release", "Three defects. Who noticed?",
                   "Both apps passed the same fifty checks. When we introduced three defects in copies, the tests on the left caught one. The tests on the right caught all three. What changed?",
                   [["Defects caught by developer tests", "1 / 3", "3 / 3"]], None)}
        moment = report.load(RUN / "boundary-effect.json")["alert_s"]
        yield {
            "pt": (moment-2, moment+12, 1, "Aos dezessete minutos, a Baliza apontou dois casos sem teste. Zerar o estoque e vender a última unidade. Nove segundos depois, o agente salvou o teste."),
            "en": (moment-2, moment+12, 1, "Seventeen minutes in, Baliza flagged two missing cases. Set stock to zero and sell the last unit. Nine seconds later, the agent saved the test.")}
    for item in director.script(rows, times, paths, False):
        if len(item)==4:
            # Each clip spans its own phase. Choose the same frames in both editions.
            yield {"pt":translate(item), "en":item}
            continue
        chapter,title,caption,table,images = item
        if chapter == "Field test" and has_proof:
            continue
        if chapter == "Baliza Lab  /  End":
            yield {
                "pt": ("Baliza Lab  /  Conclusão", "O que este teste mostra?",
                       "Vimos uma diferença nesta rodada. Para medir o efeito da orientação inicial, o próximo teste pode usar duas cópias do mesmo código. Narração e dublagem com vozes sintéticas.", [], None),
                "en": (chapter, title, "This is one paired run. A follow-up could use two copies of the same code to isolate the effect of the initial guidance. Both audio tracks use synthetic voices.", [], None)}
            continue
        if "/  First actions" in chapter and all(rows[4,a].get("first_edit") for a in "AB"):
            translated = translate(item)
            if rows[4,"A"].get("early_reads")==0 and rows[4,"B"].get("early_reads",0)>0:
                yield {
                    "pt": (translated[0], translated[1], "Antes da primeira edição, A não pediu nenhuma leitura de código. B consultou os arquivos várias vezes. A primeira execução dos testes mostra por que vale conferir o que já existia.",translated[3], images),
                    "en": (chapter, title, "Before the first save, A requested no source reads. B read files repeatedly. The first local test run shows why existing code is worth checking.",table,images)}
                continue
        if sample and chapter.startswith("Release 02"):
            break
        if match := re.fullmatch(r"Release (0\d)\s+/\s+\d+× footage",chapter):
            yield {"pt": (f"Fase {match[1]}  /  Imagens aceleradas",*translate(item)[1:]),
                   "en": (f"Release {match[1]}  /  Accelerated footage",*item[1:])}
        else:
            yield {"pt":translate(item), "en":item}
        if chapter == "Handoff  /  Evidence":
            a,b = rows[4,"A"], rows[4,"B"]
            if a.get("elapsed") and b.get("elapsed"):
                yield {
                    "pt": ("Manutenção  /  Fase 4", "Quanto tempo levou a mudança?",
                           "Os relógios incluem revisões e correções. Cada agente herdou um projeto diferente. A estrutura, a documentação e as escolhas de cada agente podem ter influenciado o tempo.",
                           [["Até a primeira entrega",report.clock(a["initial"]),report.clock(b["initial"])],
                            ["Até a entrega final",report.clock(a["elapsed"]),report.clock(b["elapsed"])],
                            ["Execuções dos testes locais",a["runs"],b["runs"]]],None),
                    "en": ("Handoff  /  Phase 4", "How long did the change take?",
                           "The clocks include reviews and corrections. The two agents inherited different projects. Structure, documentation and each agent's choices may all have affected the timing.",
                           [["To first submission",report.clock(a["initial"]),report.clock(b["initial"])],
                            ["To last submission",report.clock(a["elapsed"]),report.clock(b["elapsed"])],
                            ["Local test runs",a["runs"],b["runs"]]],None)}


def sample_index(frames):
    return round(frames*RATE/FPS)


def audio_chunk(pcm, start_frame, end_frame):
    size = 2*(sample_index(end_frame)-sample_index(start_frame))
    head = bytes(2*round(START*RATE))
    assert len(head)+len(pcm) <= size
    return head + pcm + bytes(size-len(head)-len(pcm))


def cues(text, start, duration):
    """Break narration at sentence and word boundaries into two-line subtitle cues."""
    blocks = []
    for sentence in re.split(r"(?<=[.?!])\s+(?=[A-ZÀ-Ý])", text.strip()):
        lines = textwrap.wrap(sentence, width=42, break_long_words=False, break_on_hyphens=False)
        for i in range(0,len(lines),2):
            blocks.append("\n".join(lines[i:i+2]))
    weights = [max(len(s),24) for s in blocks]
    step = duration / sum(weights)
    cursor = start
    for block, weight in zip(blocks, weights):
        end = cursor + weight*step
        yield cursor, end, block
        cursor = end


def timestamp(seconds):
    ms = round(seconds * 1000)
    return director.clock(ms//1000) + f",{ms%1000:03d}"


def metadata(folder, lang, chapters, subtitles, frame_count):
    with (folder/f"chapters-{lang}.txt").open("w",encoding="utf8") as f:
        print(";FFMETADATA1",file=f)
        for (a,label),(b,_) in zip(chapters,chapters[1:]+[(frame_count,"")]):
            title = re.sub(r"([\\;#=])",r"\\\1",label)
            print(f"[CHAPTER]\nTIMEBASE=1/{FPS}\nSTART={a}\nEND={b}\ntitle={title}",file=f)
    with (folder/f"subtitles-{lang}.srt").open("w",encoding="utf8") as f:
        for i,(start,end,caption) in enumerate(subtitles,1):
            print(f"{i}\n{timestamp(start)} --> {timestamp(end)}\n{caption}\n",file=f)


def mux(folder, language, destination):
    # Portuguese edition has two audio tracks. English edition opens directly in English.
    langs = LANGS if language=="pt" else ("en",)
    inputs=["-i",str(folder/f"cut-{language}.mp4")]
    streams=["-map","0:v:0"]
    tags=[]
    for kind, prefix, suffix in [("a","narration","wav"),("s","subtitles","srt")]:
        for index,lang in enumerate(langs):
            iso,tag=LABELS[lang]
            streams.extend(["-map",f"{len(inputs)//2}:{kind}:0"])
            inputs.extend(["-i",str(folder/f"{prefix}-{lang}.{suffix}")])
            tags.extend([f"-metadata:s:{kind}:{index}",f"language={iso}",
                         f"-metadata:s:{kind}:{index}",f"handler_name={tag}",
                         f"-metadata:s:{kind}:{index}",f"title={tag}",
                         f"-disposition:{kind}:{index}","default" if kind=="a" and index==0 else "0"])
    meta=str(len(inputs)//2)
    inputs.extend(["-i",str(folder/f"chapters-{language}.txt")])
    tmp=destination.with_suffix(".partial.mp4")
    subprocess.run(["ffmpeg","-nostdin","-v","error","-y",*inputs,*streams,"-map_metadata",meta,
                    "-map_chapters",meta,"-c:v","copy","-c:a","aac","-b:a","96k","-ar","44100",
                    "-af","loudnorm=I=-16:TP=-1.5:LRA=9","-c:s","mov_text",*tags,
                    "-metadata","title=Baliza Lab · Pawline","-movflags","+faststart",str(tmp)],check=True)
    if tmp.is_file():
        optional_subtitles(tmp)
    tmp.replace(destination)


def optional_subtitles(path):
    """FFmpeg's MP4 muxer can enable the first subtitle despite disposition 0.

    Disable only the subtitle tracks' enabled flag so that captions stay selectable
    and do not cover the cards. The chapter and language tracks are independent.
    """
    with path.open("r+b") as file, mmap.mmap(file.fileno(),0) as data:
        def boxes(start, end, name):
            while start+8<=end:
                size=int.from_bytes(data[start:start+4],"big")
                offset=8
                if size==1:
                    size=int.from_bytes(data[start+8:start+16],"big")
                    offset=16
                if size==0:
                    size=end-start
                if size<offset or start+size>end:
                    raise ValueError("Invalid MP4 box length")
                if data[start+4:start+8]==name:
                    yield start+offset,start+size
                start+=size
        for movie in boxes(0,len(data),b"moov"):
            for track in boxes(*movie,b"trak"):
                if any(data[a+8:a+12]==b"sbtl" for media in boxes(*track,b"mdia")
                       for a,b in boxes(*media,b"hdlr") if b-a>=12):
                    for a,b in boxes(*track,b"tkhd"):
                        if b-a>=4:
                            data[a+3] &= 0xfe


def slide(page, item, lang, target, opening):
    gap, problems=page.evaluate("""async ([item,lang,opening])=>{
        const gap=await card(item,lang,opening)
        return [gap,[...document.querySelectorAll('h1,.item,.caption,.t,.ep')].filter(e=>e.scrollWidth>e.clientWidth+1).length]
    }""",[item,lang,opening])
    if problems or gap<7:
        raise ValueError((lang,item[1],gap,problems))
    page.screenshot(path=str(target),type="jpeg",quality=95)


def highlight_log(folder, source):
    """Magnify the lower right event log from this exact frame, retaining the original clock."""
    dest = folder / ("log-" + source.name)
    if not dest.exists() or source.stat().st_mtime > dest.stat().st_mtime:
        zoom = ("split[full][crop];[full]drawbox=x=0:y=0:w=iw:h=ih:color=black@0.52:t=fill,"
                "drawbox=x=974:y=916:w=880:h=96:color=0x5ce1c2:t=3[bg];"
                "[crop]crop=872:90:978:918,scale=1744:180:flags=lanczos,"
                "pad=iw+8:ih+8:4:4:0x5ce1c2[zoom];[bg][zoom]overlay=84:456")
        subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-y","-i",str(source),
                        "-filter_complex",zoom,"-frames:v","1","-q:v","2",str(dest)],check=True)
    return dest


def render(sample=False):
    from playwright.sync_api import sync_playwright
    folder = OUT / ("sample" if sample else "master")
    folder.mkdir(parents=True,exist_ok=True)
    rows,warnings=report.collect(RUN)
    times,paths=film.frames()
    if not sample and (warnings or not (RUN/"STOP").exists() or not all(rows[4,a].get("final") for a in "AB")):
        raise ValueError(warnings or "Recording still in progress")
    playlist={lang:[] for lang in LANGS}
    chapters={lang:[] for lang in LANGS}
    subs={lang:[] for lang in LANGS}
    with ExitStack() as stack:
        tracks={lang:stack.enter_context(wave.open(str(folder/f"narration-{lang}.wav"),"wb")) for lang in LANGS}
        for track in tracks.values():
            track.setparams((1,2,RATE,0,"NONE","not compressed"))
        engine=stack.enter_context(sync_playwright())
        browser=engine.chromium.launch(channel="msedge",headless=True,args=["--allow-file-access-from-files"])
        stack.callback(browser.close)
        page=browser.new_page(viewport=dict(width=1920,height=1080))
        page.goto((LAB/"cards.html").as_uri())
        phases = iter(zip(("Abrir a clínica","Expandir o negócio","Mudar as regras","Trocar de agente"),director.LABELS))
        for j,pair in enumerate(story(rows,times,paths,sample)):
            is_card = len(pair['en'])==5
            text = {lang:item[2 if is_card else 3] for lang,item in pair.items()}
            audio = {lang:narrate(text[lang],folder/f"voice-{j:02d}-{lang}.wav",lang) for lang in LANGS}
            count = len(playlist["pt"])
            duration = max(len(a)/(RATE*2) for a in audio.values()) + 1.1
            if not is_card:
                start,end,speed,_=pair["en"]
                if j==1 and speed==1:
                    labels=("O aviso de estoque","The stock reminder")
                else:
                    labels=next(phases)
                    labels=(labels[0]+" · imagens aceleradas",labels[1]+" · accelerated footage")
                for lang, label in zip(LANGS,labels):
                    chapters[lang].append((count,label))
                # Compress quiet stretches while retaining their original on-screen clock.
                duration=max(duration,min((end-start)/speed,14))
            length=math.ceil(duration*FPS)
            for lang in LANGS:
                tracks[lang].writeframesraw(audio_chunk(audio[lang],count,count+length))
                subs[lang].extend(cues(text[lang],count/FPS+START,len(audio[lang])/(RATE*2)))
                if is_card:
                    item=pair[lang]
                    img=folder/f"slide-{j:02d}-{lang}.jpg"
                    slide(page,item,lang,img,j==0 and has_intro(item))
                    playlist[lang].extend([img]*length)
                    chapters[lang].append((count,item[1]))
                else:
                    for i in range(length):
                        ms=round(1000*(start+(end-start)*i/max(1,length-1)))
                        source=paths[max(0,bisect.bisect_right(times,ms)-1)]
                        if j==1 and speed==1 and i>=FPS*2.5:
                            source=highlight_log(folder,source)
                        playlist[lang].append(source)
            print("Scene",j,"through",director.clock(len(playlist["pt"])/FPS),flush=True)
    assert len(playlist["pt"])==len(playlist["en"])
    for lang in LANGS:
        metadata(folder,lang,chapters[lang],subs[lang],len(playlist[lang]))
    for lang,name in zip(LANGS,("Pawline-Comparison","Pawline-English")):
        # Keep legacy renders separate from the approved English-first film.
        legacy = (OUT / "studio" / "picture-lock.json").exists()
        dest=(folder if sample or legacy else RUN)/(name+".mp4")
        film.encode(folder/f"cut-{lang}.mp4",iter(playlist[lang]),FPS)
        mux(folder,lang,dest)
        print(dest.name,director.clock(len(playlist[lang])/FPS),len(chapters[lang]),"chapters",flush=True)


def has_intro(item):
    return bool(item[3]) and item[3][0][1:] == ["1 / 3","3 / 3"]


if __name__=="__main__":
    import sys
    render("--sample" in sys.argv)
