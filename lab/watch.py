"""Create a portable, network-free screening room beside the local video files."""
from fractions import Fraction
from base64 import b64encode
import json
from pathlib import Path
import re


def chapters(path):
    rows = []
    for section in path.read_text('utf-8-sig').split('[CHAPTER]')[1:]:
        fields = dict(line.split('=', 1) for line in section.splitlines()
                      if '=' in line and not line.startswith((';', '#')))
        base = Fraction(fields.get('TIMEBASE', '1/1000000000'))
        title = re.sub(r'\\(.)', r'\1', fields['title'])
        rows.append([float(int(fields['START']) * base), title])
    return rows


def subtitles(path):
    """Convert local SRT timecodes to WebVTT while preserving cue text and UTF-8."""
    text = path.read_text('utf-8-sig')
    clock = r'(\d{2,}:\d{2}:\d{2}),(\d{3})'
    text, count = re.subn(rf'^{clock}\s+-->\s+{clock}$', r'\1.\2 --> \3.\4', text, flags=re.M)
    if not count:
        raise ValueError(f"No subtitle times found in {path.name}")
    return b64encode(('WEBVTT\n\n' + text).encode('utf-8')).decode('ascii')


def main(home=None):
    if home is None:
        if __package__:
            from .setup_run import RUN
        else:
            from setup_run import RUN
        home = RUN
    home = Path(home)
    master = home / 'edit' / 'studio' / 'ready'
    data = chapters(master / 'chapters-en.txt')
    payload = json.dumps(data, ensure_ascii=False).replace('<', r'\u003c')
    page = PAGE
    for lang in ('en', 'pt'):
        page = page.replace(f'/*VTT-{lang}*/', subtitles(master / f'subtitles-{lang}.srt'))
    target = home / 'Pawline-Watch.html'
    target.write_text(page.replace('/*CHAPTERS*/', payload), encoding='utf-8')
    return target


PAGE = r"""<!doctype html>
<html lang="en" translate="no"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; media-src 'self' file: data:">
<title>Pawline · Baliza Lab</title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;color:#eff4ff;background:radial-gradient(ellipse at 0 0,#1b2745,transparent 64%),radial-gradient(ellipse at 100% 100%,#133133,transparent 58%),#0a0e19;font:16px/1.4 "Segoe UI",sans-serif}
main{max-width:1800px;margin:auto;padding:clamp(14px,3vw,52px)}
header,.brand,nav,.switch,.controls,.legend,footer{display:flex;align-items:center;flex-wrap:wrap;gap:12px}
header,footer{justify-content:space-between}
.brand{font-size:25px;letter-spacing:-.7px;font-weight:650;gap:7px}
.brand span{color:#aabbd8;font-weight:350}
.brand svg{width:36px;margin-right:4px}
button,a{font:inherit;color:#bbcce7;cursor:pointer;text-decoration:none;border:none;background:none}
button:hover,a:hover{color:white;background:#23324a}
:focus-visible{outline:2px solid #69e4c8;outline-offset:-2px}
.switch{gap:3px;padding:4px;background:#0c1323;border:1px solid #354560;border-radius:13px}
.switch button{border-radius:9px;font-size:14px;padding:8px 15px}
.switch label,.switch>span{padding:0 6px;font:14px Consolas,monospace;color:#a7b9d8}
select{font:14px "Segoe UI",sans-serif;color:#e5ecff;background:#263751;border:0;border-radius:9px;padding:8px 12px}
[aria-pressed=true]{background:#263751;color:#fff;font-weight:600}
h1{margin:0 auto 0 0;font-size:clamp(24px,2.6vw,43px);letter-spacing:-.035em;line-height:1.1}
.legend{margin:26px 0 20px;color:#c4cfe3;gap:20px}
.legend b{color:#111a2b;padding:3px 8px;background:#b1b4ff;border-radius:6px;margin-right:7px}
.legend span:last-child b{background:#65e4c1}
.stage{display:grid;grid-template-columns:minmax(0,1fr) minmax(275px,23%);gap:18px}
video,aside{display:block;border:1px solid #334562;border-radius:18px;overflow:hidden}
video{width:100%;aspect-ratio:16/9;background:#050914}
aside{position:relative;background:#111a2be0;min-height:0}
.contents{position:absolute;inset:0;display:flex;flex-direction:column}
h2,small{font:14px Consolas,monospace;color:#a7b9d8;letter-spacing:1.8px;text-transform:uppercase}
h2{padding:18px 20px;border-bottom:1px solid #2a3a54;margin:0}
#list{overflow:auto;scrollbar-color:#3a4e70 transparent}
#list button{width:100%;display:grid;grid-template-columns:auto 1fr;align-items:baseline;text-align:left;padding:15px;gap:14px;font-size:15px;border-left:3px solid transparent;border-bottom:1px solid #25334a}
#list [aria-current=true]{background:#1d343e;border-left-color:#60dfbe;color:#fff}
time{font:14px Consolas,monospace;color:#9ea9ed}
[aria-current=true] time{color:#69e4c8}
footer{margin-top:22px;gap:16px}
nav{gap:8px}
a{border-radius:10px;padding:10px 15px;background:#172237;border:1px solid #33445e;font-size:15px}
a:after{content:" ↗";color:#69e4c8}
#error{color:#ffb692}
@media(max-width:950px){.stage{grid-template-columns:1fr}.contents{position:static;max-height:40vh}footer{align-items:flex-start;flex-direction:column}}
@media(max-width:700px){h1{width:100%}.legend{font-size:14px;gap:14px}.switch button{padding:8px 10px}}
</style>
<main><header>
<div class="brand"><svg viewBox="0 0 50 50" aria-hidden="true"><path d="M4 42 21 7h11L15 42z" fill="#adb1ff"/><path d="m23 42 11-23 12 23H35l-1-4-2 4z" fill="#5ce1c2"/></svg>Baliza <span>Lab</span></div>
<div class="controls">
<div class="switch" role="group" aria-label="Audio language">
<span>Audio</span>
<button data-lang="en" aria-pressed="true">English</button>
<button data-lang="pt" aria-pressed="false">Portuguese</button>
</div>
<div class="switch">
<label for="cc">CC</label><select id="cc" aria-label="Closed captions">
<option value="off" selected>Off</option><option value="en">English</option><option value="pt">Portuguese</option>
</select></div>
</div></header>
<div class="legend"><h1>Pawline · Veterinary SaaS</h1><span><b>A</b>Without Baliza</span><span><b>B</b>With Baliza</span></div>
<div class="stage">
<video controls playsinline preload="metadata" src="Pawline-Comparison.mp4" aria-label="Pawline comparison">
<track kind="subtitles" label="English" srclang="en" src="data:text/vtt;charset=utf-8;base64,/*VTT-en*/">
<track kind="subtitles" label="Portuguese" srclang="pt" src="data:text/vtt;charset=utf-8;base64,/*VTT-pt*/">
</video>
<aside><div class="contents"><h2>Chapters</h2><div id="list"></div></div></aside>
</div>
<div id="error" role="alert"></div>
<footer><small>Explore the run</small><nav><a href="Pawline-Real-Time.mp4">Real time</a><a href="Pawline-12x.mp4">12× video</a>
<a href="Pawline-Replay.html">Interactive replay</a><a href="Pawline-Report.html">Report</a></nav></footer>
</main>
<script>
const chapters=/*CHAPTERS*/;
const query=s=>document.querySelector(s),player=query('video'),list=query('#list');
const cc=query('#cc');
let lang='en',pending=null,current=-1;
function captions(){
 const chosen=player.querySelector('track[srclang="'+cc.value+'"]')?.track;
 for(const track of player.textTracks){
   if(['subtitles','captions'].includes(track.kind))track.mode=track===chosen?'showing':'disabled';
 }
}
cc.onchange=captions;
player.textTracks.onchange=()=>{
 if(pending)return;
 const active=Array.from(player.textTracks).find(t=>t.mode==='showing'&&['subtitles','captions'].includes(t.kind));
 cc.value=active?.language.startsWith('pt')?'pt':active?'en':'off';
};
function stamp(t){
 const s=Math.floor(t),m=Math.floor(s/60),h=Math.floor(m/60),pad=x=>String(x).padStart(2,'0');
 return (h?h+':':'')+pad(m%60)+':'+pad(s%60);
}
function highlight(){
 const sec=pending?.time??player.currentTime;
 let i=-1;
 chapters.forEach(([start],n)=>{if(start<=sec)i=n});
 if(i===current)return;
 list.children[current]?.removeAttribute('aria-current');
 current=i;
 const active=list.children[i];
 if(!active)return;
 active.setAttribute('aria-current','true');
 const box=active.getBoundingClientRect(),area=list.getBoundingClientRect();
 if(box.top<area.top||box.bottom>area.bottom)list.scrollTop+=box.top-area.top-area.height/3;
}
function draw(){
 for(const [start,title] of chapters){
   const b=document.createElement('button'),t=document.createElement('time'),s=document.createElement('span');
   t.textContent=stamp(start);s.textContent=title;b.append(t,s);
   b.onclick=()=>{if(pending)pending.time=start;else player.currentTime=start;highlight()};
   list.append(b);
 }
 highlight();
}
document.querySelectorAll('[data-lang]').forEach(b=>b.onclick=()=>{
 if(lang===b.dataset.lang)return;
 pending??={time:player.currentTime,playing:!player.paused,rate:player.playbackRate};
 lang=b.dataset.lang;player.pause();query('#error').textContent='';
 document.querySelectorAll('[data-lang]').forEach(x=>x.setAttribute('aria-pressed',x.dataset.lang===lang));
 player.src=lang==='pt'?'Pawline-Portuguese.mp4':'Pawline-Comparison.mp4';
});
player.onloadedmetadata=()=>{
 captions();
 if(pending){
  const {time,playing,rate}=pending;pending=null;
  player.currentTime=Math.min(time,player.duration);player.playbackRate=rate;
  if(playing)player.play().catch(()=>{});
 }
 highlight();
};
player.ontimeupdate=highlight;player.onseeked=highlight;
player.onerror=()=>{query('#error').textContent='Could not open the local video.'};
captions();
draw();
</script></html>"""


if __name__ == "__main__":
    print(main())
