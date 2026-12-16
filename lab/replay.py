"""Export the Pawline recording as a single offline, seekable HTML file."""

import base64
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import zlib
from contextlib import closing


LAB = Path(__file__).resolve().parent
RUN = LAB.parent / "build" / "Pawline-Terra-61-API"


def number(x):
    return x if isinstance(x, (float, int)) and 0 <= x <= 2**53 - 1 and math.isfinite(x) else 0


def mapping(x):
    return x if isinstance(x, dict) else {}


def sequence(x):
    return x if isinstance(x, list) else []


def meter_snapshot(value):
    """Export only counters shown by the stage, preserving unknowns and historical previews."""
    meter = mapping(value)
    status = meter.get("status")
    if status not in ("waiting", "running", "imaging", "checking", "complete", "paused", "error", "budget", "retrying"):
        return None
    counts = ("requests", "images", "input", "cached", "cache_write", "output", "reasoning", "total",
              "pending_chars", "pending_input", "pending_output", "retry", "retries", "retry_delay", "uncertain")
    dollars = ("cost", "cost_images", "cost_input", "cost_cached", "cost_write", "cost_output",
               "pending_cost")
    result = {"status": status}
    for key in counts + dollars:
        v = meter.get(key)
        types = (int,) if key in counts else (int, float)
        result[key] = v if type(v) in types and 0 <= v < 2**53 else None
    if result["cache_write"] is None:
        result["cost_write"] = None
    return result


class Photos:
    """Resolve only local preview files. Identical photos share one data URI."""

    def __init__(self, run):
        self.root = run / "shots"
        self.paths, self.digests, self.images = {}, {}, []

    def index(self, name):
        if not isinstance(name, str) or not re.fullmatch(r"shots/[\w .-]+\.(?:jpe?g|png)", name, re.I):
            return None
        if name in self.paths:
            return self.paths[name]
        self.paths[name] = None
        file = self.root / name[6:]
        try:
            if file.resolve() != file or not file.is_file() or file.stat().st_nlink > 1:
                return None
            content = file.read_bytes()
        except (OSError, RuntimeError):
            return None
        if content.startswith(b"\xff\xd8\xff"):
            mime = "jpeg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "png"
        else:
            return None
        digest = hashlib.sha256(content).digest()
        if digest not in self.digests:
            self.digests[digest] = len(self.images)
            self.images.append(f"data:image/{mime};base64," + base64.b64encode(content).decode("ascii"))
        self.paths[name] = self.digests[digest]
        return self.paths[name]


def panel(data, photos):
    """Keep only renderer inputs. Numeric fields are interpolated directly in stage.html."""
    data = mapping(data)
    files = {k: int(number(v)) for k, v in mapping(data.get("files")).items()}
    stats = mapping(data.get("m"))
    sizes = mapping(mapping(stats.get("details")).get("module_lines"))
    modules = {k: int(number(v)) for k, v in sizes.items() if k in files and k != "__proto__"}
    fields = ("lines", "prod", "largest", "cycles", "tests", "complexity", "longest_line", "comments", "linked_files")
    metrics = {k: stats[k] if type(stats.get(k)) is int and 0 <= stats[k] < 2**53 else None for k in fields}
    metrics["details"] = {"module_lines": modules}
    metrics["edges"] = [e for e in sequence(stats.get("edges")) if isinstance(e, list)
                        and len(e) == 2 and all(isinstance(s, str) and s in modules for s in e)]
    graph = {k:int(number(v)) for k,v in mapping(stats.get("graph_nodes")).items()
             if k in files and k != "__proto__"}
    if graph:
        metrics["graph_nodes"] = graph
        metrics["graph_links"] = [
            row for row in sequence(stats.get("graph_links"))
            if isinstance(row,list) and len(row)==3 and all(isinstance(x,str) for x in row)
            and row[0] in graph and row[1] in graph and row[0]!=row[1]
            and row[2] in ("import","asset","http","test","package")]
    arm = dict(
        status=str(data.get("status") or "No saved state"), test=str(data.get("test") or "—"),
        files=files, file=str(data.get("file") or ""), m=metrics,
        line=int(number(data.get("line"))) or 1, save=number(data.get("save")),
        edits=[int(number(n)) for n in sequence(data.get("edits"))],
        code=[str(s) for s in sequence(data.get("code"))],
        log=[[number(row[0]), str(row[1]), str(row[2])] for row in sequence(data.get("log"))[-3:]
             if isinstance(row, list) and len(row) >= 3],
        shots={view: i for view, name in mapping(data.get("shots")).items()
               if (i := photos.index(name)) is not None},
    )
    if type(data.get("draft")) is bool:
        arm["draft"] = data["draft"]
    lines = data.get("draft_lines")
    if type(lines) is int and 0 <= lines < 2**53:
        arm["draft_lines"] = lines
    if meter := meter_snapshot(data.get("meter")):
        arm["meter"] = meter
    return arm


def read_frames(db, photos):
    frames = []
    for t, blob in db.execute("SELECT t, state FROM frames ORDER BY t, rowid"):
        if not isinstance(t, (float, int)) or t != number(t) or not isinstance(blob, bytes):
            continue
        try:
            state = json.loads(zlib.decompress(blob))
        except (zlib.error, ValueError, RecursionError):
            continue
        if not isinstance(state, dict) or not any(mapping(state.get(a)) for a in "AB"):
            continue
        arms = {a: panel(state.get(a), photos) for a in "AB"}
        frames.append([t, dict(arms, phase=int(number(state.get("phase"))))])
    return frames


def phase_starts(run, frames):
    """Skip the queued state when a recorded start gate is available."""
    def gate(n):
        path = run / f"A/.trial/go{n}"
        try:
            if path.resolve() == path and path.is_file() and path.stat().st_nlink == 1:
                return number(float(path.read_text("ascii")))
        except (OSError, ValueError, RuntimeError):
            pass
        return 0

    origin = gate(1)
    starts = {}
    for n in range(1, 5):
        times = [t for t, frame in frames if frame["phase"] == n]
        if times:
            offset = max(0, gate(n) - origin) if origin else 0
            starts[n] = next((t for t in times if t >= offset), times[0])
    return starts


def recording(run):
    photos = Photos(run)
    dbfile = run / "timeline.db"
    frames = []
    if dbfile.is_file():
        with closing(sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='frames'").fetchone():
                frames = read_frames(db, photos)
    last = max((int(f.stem) for f in (run / "film").glob("*.jpg") if f.stem.isdecimal()), default=0)
    duration = max(last / 1000, frames[-1][0] if frames else 0)
    if not frames or frames[0][0] > 0:
        blank = panel({"status": "Awaiting first frame" if frames else "No recorded frames"}, photos)
        frames.insert(0, [0, dict(A=blank, B=blank, phase=0)])
    return dict(frames=frames, images=photos.images, duration=duration, starts=phase_starts(run, frames))


PLAYER = r"""
<style>
.rec{color:#77e0c6}.dot{background:#62dbbf;box-shadow:0 0 14px #62dbbf55}
#tools{gap:12px;border-top:1px solid #293750;font:14px 'Segoe UI',sans-serif}
#tools :is(button,select){font:inherit;font-weight:600;padding:7px 10px;height:34px}
#tools button:disabled{opacity:.42;cursor:default}
#tools button:hover:enabled,#tools select:hover{border-color:#9aa9c4}
#tools :focus-visible{outline:2px solid #adc4ff;outline-offset:2px}
#tools #play{width:78px;color:#102a27;background:#66dec2;border:0}
#track,#jumps{display:flex;align-items:center;gap:6px}
#track{flex:1;min-width:0;gap:13px}
#seek{min-width:0;cursor:pointer;margin:0}
#times{font:14px Consolas,monospace;color:#dce6fc;white-space:nowrap}
#jumps span{color:#aebfdb;margin-right:4px}
#jumps [aria-current=step]{border-color:#a9abff;color:#dcddff;background:#393e67}
@media(max-width:830px){
 #tools{flex-wrap:wrap;justify-content:center;gap:2px 6px;padding:2px 5px;font-size:12px}
 #tools :is(button,select){height:25px;padding:1px 6px}
 #tools #play{width:53px}
 #track{flex-basis:100%;order:-1;height:21px}
 #times{font-size:12px}
 #jumps{gap:3px}
}
@media(max-width:390px){#jumps span{display:none}#tools{gap:2px}#tools :is(button,select){padding:1px 3px}}
</style>
<footer class="tools" id="tools" aria-label="Replay controls">
 <button id="play" title="Play or pause (Space)">Play</button>
 <select id="speed" aria-label="Playback speed">
  <option value="1">1×</option><option value="2">2×</option><option value="5">5×</option>
  <option value="10">10×</option><option value="20">20×</option><option value="60">60×</option>
 </select>
 <div id="track"><input id="seek" type="range" min="0" step="any" aria-label="Seek in recording">
 <output id="times" for="seek"></output></div>
 <select id="mode" aria-label="Panel view">
  <option value="auto">Auto</option><option value="code">Code</option>
  <option value="graph">Graph</option><option value="preview">Preview</option>
 </select>
 <div id="jumps" role="group" aria-label="Jump to phase"><span>Phase</span></div>
</footer>
<script id="recording" type="application/json">__RECORDING__</script>
<script>
window.replay=true;
(()=>{
 const {frames,images,duration,starts={}}=JSON.parse($('recording').textContent);
 $('recording').remove();
 for(const [,f] of frames)for(const a of ['A','B']){
   const shots=f[a].shots;
   for(const key of Object.keys(shots))shots[key]=images[shots[key]];
 }
 const play=$('play'),seek=$('seek'),speed=$('speed'),mode=$('mode');
 let t=0,playing=false,drag=false,anchor=0,lastDraw=-Infinity,prev='',pending=false;
 const buttons=phases.map((name,i)=>{
   const first=starts[i+1]??frames.find(([,f])=>f.phase===i+1)?.[0];
   const b=document.createElement('button');
   b.textContent=i+1;b.disabled=first==null;
   b.title='Phase '+(i+1)+' · '+name+(b.disabled?' · unavailable':' · '+fm(first));
   b.setAttribute('aria-label',b.title);
   b.onclick=()=>jump(first);
   $('jumps').append(b);return b;
 });
 seek.max=duration;seek.disabled=play.disabled=!duration;
 function render(){
   // An upper bound keeps simultaneous saves in capture order, also after a backward seek.
   let lo=0,hi=frames.length;
   while(lo+1<hi){
     const mid=(lo+hi)>>1;
     if(frames[mid][0]<=t)lo=mid;else hi=mid;
   }
   const f=frames[lo][1],key=[lo,mode.value,Math.floor(t)].join('/');
   if(key!==prev){
     draw(f,t,mode.value,'REPLAY');
     for(const a of ['A','B']){
       const empty=mode.value==='preview'&&!Object.keys(f[a].shots).length
         ? 'No preview captured at this point'
         : mode.value==='graph'&&!Object.keys(f[a].m.details.module_lines).length
           ? 'Waiting for a source file' : '';
       if(empty)$(a).querySelector('.pane').innerHTML='<div class="empty">'+empty+'</div>';
     }
     buttons.forEach((b,i)=>b.setAttribute('aria-current',f.phase===i+1?'step':'false'));
     prev=key;
   }
   play.textContent=playing?'Pause':t>=duration&&duration?'Restart':'Play';
   seek.value=t;
   const stamp=fm(t)+' / '+fm(duration);
   $('times').textContent=stamp;
   seek.setAttribute('aria-valuetext',stamp);
 }
 function jump(value){
   t=Math.max(0,Math.min(duration,value));
   if(t===duration)playing=false;
   anchor=performance.now();render();
 }
 function schedule(){
   if(playing&&!pending){pending=true;requestAnimationFrame(tick)}
 }
 function tick(now){
   pending=false;
   if(!playing)return;
   if(!drag)t=Math.min(duration,t+Math.max(0,now-anchor)*Number(speed.value)/1000);
   anchor=now;
   if(t>=duration)playing=false;
   if(!drag&&(!playing||now-lastDraw>=75)){render();lastDraw=now}
   schedule();
 }
 play.onclick=()=>{
   if(t>=duration)t=0;
   playing=!playing;anchor=performance.now();render();
   schedule();
 };
 mode.onchange=render;
 seek.onpointerdown=()=>{drag=true};
 const release=()=>{if(drag){drag=false;anchor=performance.now()}};
 addEventListener('pointerup',release);addEventListener('pointercancel',release);addEventListener('blur',release);
 seek.oninput=()=>jump(Number(seek.value));
 addEventListener('keydown',e=>{
   if(e.ctrlKey||e.altKey||e.metaKey||e.target.matches('input,select,button'))return;
   if(e.code==='Space'){e.preventDefault();if(!e.repeat)play.click()}
   else if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();jump(t+(e.key==='ArrowRight'?5:-5))}
 });
 size();render();
})();
</script>
"""


def html(data):
    text = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    text = text.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    stage = (LAB / "stage.html").read_text(encoding="utf-8")
    if stage.count("<!--PLAYER-->") != 1:
        raise ValueError("Missing or ambiguous stage player slot")
    policy = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:;
                 style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">"""
    stage = stage.replace("<head>", "<head>" + policy, 1)
    stage = stage.replace("<title>Baliza Lab · Pawline</title>", "<title>Baliza Lab · Pawline replay</title>")
    return stage.replace("<!--PLAYER-->", PLAYER.replace("__RECORDING__", text))


def main():
    RUN.mkdir(parents=True, exist_ok=True)
    data = recording(RUN)
    output = RUN / "Pawline-Replay.html"
    output.write_text(html(data), encoding="utf-8")
    print(f"{output} ({data['duration']:.1f} s, {len(data['images'])} unique previews)")


if __name__ == "__main__":
    main()
