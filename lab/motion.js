const main=document.querySelector("main"), root=gsap.timeline({paused:true});
function stamp(i){return '<span class="stamp '+(i?'b':'a')+'"><i>'+(i?'B':'A')+'</i>'+(i?'With Baliza':'Without Baliza')+'</span>'}
function tag(s){return '<div class="sash">'+s+'</div>'}
function at(x,y,content,css='',cl=''){return '<div class="abs '+cl+'" style="left:'+x+'px;top:'+y+'px;'+css+'">'+content+'</div>'}
function entry(tl,el,t=0,amount=32){tl.fromTo(el,{opacity:0,y:amount},{opacity:1,y:0,duration:.49,stagger:.09,ease:'power3.out'},t)}
function duo(fn){return [0,1].map((i)=>fn(i,i?'b':'a')).join('')}
function cold(s,t,d){
 const disks=duo((i,c)=>'<div class="'+c+' wheel" style="position:relative;width:530px;height:530px;text-align:center"><svg width="530" height="530" viewBox="0 0 530 530"><circle cx="265" cy="265" r="230" fill="#101b2b" stroke="#28364d" stroke-width="22"/><circle class="arc" cx="265" cy="265" r="230" fill="none" stroke="currentColor" stroke-width="22" stroke-linecap="round" stroke-dasharray="1445.14" transform="rotate(-90 265 265)"/></svg>'+at(0,140,'<span style="font-size:205px">'+(i?'3':'1')+'</span><span style="font-size:100px;color:#a6b1c8">/3</span>','width:100%','big digits')+at(0,355,'BUGS CAUGHT','width:100%;font:25px Consolas;letter-spacing:3px')+at(0,558,stamp(i),'width:100%')+'</div>')
 s.innerHTML='<div class="plate pass"><div class="tag">First release &nbsp; / &nbsp; Both apps</div><div class="big" style="font-size:250px;margin:20px 0;letter-spacing:-16px">50<span class="dim"> / </span>50</div><h2>checks passed<span class="b">.</span></h2><div class="lights" style="display:flex;gap:8px;margin-top:67px">'+Array.from({length:50},(_,i)=>'<i style="width:17px;height:40px;background:'+(i%2?'#53e4c1':'#afaaff')+';border-radius:3px"></i>').join('')+'</div></div>'+
 '<div class="plate inject"><div class="tag">On isolated copies</div><div class="big" style="margin:42px 0 68px"><span style="color:var(--coral)">3</span> injected bugs</div><div style="display:flex;gap:16px">'+["Adjacent bookings","Zero stock","Last unit"].map((label,j)=>'<span class="pill" style="border:2px solid #80514b;border-radius:56px;padding:22px 44px;font-size:38px;background:#36222b"><b style="color:var(--coral);font:29px Consolas">0'+(j+1)+'</b> &nbsp; '+label+'</span>').join('')+'</div></div>'+
 '<div class="plate results"><h1 style="margin-bottom:40px;margin-top:-70px">Which tests caught them?</h1><div style="display:flex;gap:230px">'+disks+'</div></div>'
 const q=x=>s.querySelector(x),qa=x=>s.querySelectorAll(x)
 entry(t,qa('.pass>.tag,.pass>.big,.pass>h2'),0)
 t.fromTo(qa('.lights i'),{scaleY:0,opacity:0},{scaleY:1,opacity:1,duration:.22,stagger:.033,ease:'power2.out'},.47)
 t.to(q('.pass'),{opacity:0,y:-95,duration:.33,ease:'power2.in'},2.77)
 t.fromTo(q('.inject'),{opacity:0,scale:.83},{opacity:1,scale:1,duration:.5,ease:'power3.out'},3.03)
 entry(t,qa('.pill'),3.57,48)
 t.to(q('.inject'),{scale:1.09,opacity:0,duration:.33},5.5)
 entry(t,q('.results h1'),5.69)
 entry(t,qa('.wheel'),5.86,55)
 qa('.arc').forEach((el,i)=>{
   const a=i?9.28:7.43
   t.fromTo(el,{strokeDashoffset:1445.1,opacity:0},{strokeDashoffset:i?0:963.4,opacity:1,duration:i?.8:.54,ease:'power2.out'},a-.14)
   t.fromTo(qa('.digits')[i],{opacity:0,scale:.64},{scale:1,opacity:1,duration:.42,ease:'back.out(1.65)'},a)
 })
 t.to(q('.results'),{scale:1.045,duration:2,ease:'power1.inOut'},d-2.03)
}
const scenes={cold};
for(const segment of DATA.spans){
 const s=document.createElement("section"),d=segment.end-segment.start;
 main.append(s);s.id='scene-'+segment.id;
 const t=gsap.timeline();t.set(s,{visibility:'visible'},0);
 const build=scenes[segment.id]||chapter
 build(s,t,d,segment)
 if(segment!==DATA.spans.at(-1)){
  t.to(s,{opacity:0,duration:.17,ease:'none'},d-.17)
  t.set(s,{visibility:'hidden'},d)
 }else if(segment.id==='close') t.to(main,{opacity:0,duration:.8},d-.8)
 root.add(t,segment.start)
}
const end=DATA.spans.at(-1).end
root.fromTo('.track i',{scaleX:0},{scaleX:1,duration:end,ease:'none'},0)
window.__timelines={main:root};
