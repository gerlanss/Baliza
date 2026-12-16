// All scene timing is relative to the English performance.
function chapter(s,t,d,seg){
 const q=x=>s.querySelector(x), qa=x=>s.querySelectorAll(x)
 const title=(ch,name)=>tag(ch)+'<h1 class="title">'+name+'</h1>'
 const reveal=(x,sec,y=34)=>entry(t,qa(x),sec,y)
 const out=(x,sec)=>t.to(qa(x),{opacity:0,y:-30,duration:.32,ease:"power2.in"},sec)
 const pop=(x,sec)=>t.fromTo(qa(x),{scale:.91,opacity:0},{scale:1,opacity:1,duration:.48,stagger:.10,ease:'power3.out'},sec)
 const stroke=(x,time,dur)=>t.fromTo(qa(x),{scaleX:0},{transformOrigin:'0% 50%',scaleX:1,duration:dur,ease:'power3.inOut'},time)
 const g=(i)=>i?'B':'A'
 const img=(path,css='')=>'<img draggable="false" style="display:block;width:100%;'+css+'" src="media/'+path+'">'
 function slide(phase,view,index=0){
  return '<div class="windowpair abs pair'+index+'" style="inset:0">'+duo((i,c)=>
    at(80+i*890,309,stamp(i)+
     '<div class="screen" style="overflow:hidden;position:relative;margin-top:20px;border-radius:16px;box-shadow:0 15px 35px #0005">'+
     img(g(i)+phase+'-'+view+'.jpg')+'</div>','width:870px',c))+'</div>'
 }
 const metric=(i,txt,label,x=96,y=375,w=805,cls='')=>at(x+i*906,y,stamp(i)+
    '<div class="big number" style="padding-top:36px;padding-bottom:21px">'+txt+'</div><p>'+label+'</p>',
    'width:'+w+'px;border-top:2px solid var(--side);padding-top:34px', (i?'b':'a')+' metric '+cls)
 function label(tail,x=80,y=910){return at(x,y,tail,'color:#becde1;font-size:30px;line-height:1.3','tail')}
 function cntr(x,y,txt,cl='',css=''){return at(x,y,txt,'text-align:center;'+css,cl)}
 const badge=(txt,c='var(--b)')=>'<span style="display:inline-block;border:1px solid '+c+'80;font:27px Consolas;letter-spacing:1px;padding:10px 20px;border-radius:30px;background:#142236;color:'+c+'">'+txt+'</span>'
 const animCards=()=>{reveal('.metric',.6);pop('.number',1.1)}
 function changePics(names,marks){
  names.forEach((name,i)=>{
    const obj=q('.pair'+i)
    t.fromTo(obj,{x:i?100:0,y:i?0:55,opacity:0},{opacity:1,x:0,y:0,duration:.55,ease:'power3.out'},marks[i])
    t.fromTo(obj.querySelectorAll('.screen img'),{scale:1},{scale:1.075,duration:(marks[i+1]||d)-marks[i],ease:'none'},marks[i])
    if(i>0) t.to(q('.pair'+(i-1)),{opacity:0,x:-80,duration:.3,ease:'power2.in'},marks[i]-.18)
    const h=document.createElement("div");h.innerHTML=name;h.className="abs";h.style.cssText="top:935px;left:85px;color:var(--b);font:26px Consolas;letter-spacing:3px";s.append(h)
    t.fromTo(h,{opacity:0},{opacity:1,duration:.3},marks[i])
    if(i+1<names.length)t.to(h,{opacity:0,duration:.25},marks[i+1]-.28)
  })
 }
 function filmStrip(key,count,range){
    let html='<div class="abs strip" style="left:70px;top:114px;width:1780px;height:866px;overflow:hidden;border-radius:20px;border:1px solid #414c64;background:#0b1020"><div class="plane" style="position:relative;width:1780px;height:1000px;transform-origin:50% 30%">'
    for(let j=0;j<count;j++)html+='<img style="position:absolute;left:0;top:-4px;width:100%;visibility:hidden" src="media/'+key+j+'.jpg">'
    html+='</div></div>'
    s.insertAdjacentHTML('beforeend',html)
    const frames=qa('.plane img')
    frames.forEach((el,i)=>{
       const start=i*(range/count)
       t.set(el,{visibility:'visible'},start)
       if(i)t.set(frames[i-1],{visibility:'hidden'},start)
    })
 }
 function bar(x,y,val,frac,c,i){
   return at(x,y,'<div style="display:flex;align-items:center;justify-content:space-between">'+stamp(i)+'<h2 class="barval">'+val+'</h2></div><div style="background:#243249;height:32px;margin-top:24px;border-radius:8px;overflow:hidden"><div class="fill" style="background:currentColor;width:'+frac+'%;height:100%;transform-origin:0 50%"></div></div>','width:1630px',c)
 }
 switch(seg.id){
 case 'brief':
   s.innerHTML=tag("The experiment")+
    at(78,245,'<span>Same brief.</span><br><span style="color:var(--a)">Two agents.</span>','font-size:117px;line-height:1.05','big')+
    at(82,559,'<p style="font-size:41px">Build a veterinary SaaS<br>for a growing clinic.</p>','','brieftext')+
    at(82,770,stamp(0)+'&nbsp; &nbsp; &nbsp; &nbsp;'+stamp(1),'','pairnames')+
    duo((i,c)=>at(861+i*151,168+i*324,img(g(i)+'-login.jpg'),'width:832px;overflow:hidden;border:2px solid var(--side);box-shadow:0 28px 50px #02091cc0;border-radius:18px;transform-origin:center',c+' login'))
   reveal('.big',.11);reveal('.brieftext',.56)
   t.fromTo(qa('.login'),{opacity:0,x:220},{x:0,opacity:1,duration:.88,stagger:.38,ease:'power3.out'},.7)
   t.to(qa('.login'),{y:-58,duration:d-2.2,ease:'sine.inOut'},1.97)
   reveal('.pairnames .stamp',d*.43)
   t.to(q('.a.login'),{opacity:.46,duration:.55},d*.57)
   t.to(q('.b.login'),{scale:1.08,y:-100,duration:1.05,ease:'power2.inOut'},d*.62)
   break
 case 'launch':
   s.innerHTML=title('Protocol  /  Local dispatch','How close was the start?')+
    at(84,356,'0.118<span style="font-size:89px;margin-left:24px">ms</span>','font-size:196px','big b delta')+
    at(94,610,'<p>Largest gap across four phases</p>','','delta')+
    at(98,741,'<div class="ruler" style="height:58px;border-bottom:2px solid #62718e;background:repeating-linear-gradient(90deg,#62718e 0 2px,transparent 2px 42px)"></div><div style="display:flex;justify-content:space-between;margin-top:22px;font:30px Consolas;color:#a5b7d0"><span>0</span><span>0.25</span><span>0.50</span><span>0.75</span><span>1 ms</span></div>'+duo((i,c)=>at(i*198,0,'','width:7px;height:60px;background:currentColor;box-shadow:0 0 24px currentColor',c+' tick')),'width:1680px','rulerg')+
    at(1048,339,['File layout','Code comments','Test coverage'].map(t=>'<div class="option" style="font-size:38px;border-bottom:1px solid var(--rule);width:680px;padding:24px 0">'+t+'<span style="float:right;font:24px Consolas;color:var(--b);margin-top:13px">AGENT CHOICE</span></div>').join(''))
   pop('.delta',.58);stroke('.ruler',.48,1.5)
   t.fromTo(qa('.tick'),{x:950,opacity:0},{x:0,opacity:1,ease:'power4.out',duration:1,stagger:.12},1)
   qa('.option').forEach((el,i)=>entry(t,el,d*(.48+i*.146)))
   break
 case 'build':
   filmStrip('build',48,d)
   s.insertAdjacentHTML('beforeend',at(80,901,'<span class="mono" style="color:#fff">01 &nbsp; / &nbsp; Building Pawline</span><span class="mono" style="float:right;color:var(--b)">Accelerated recording</span>','width:1760px;background:#0a1324f5;padding:22px 32px;border-radius:12px;')+
      duo((i,c)=>at(i?985:92,301,'','width:267px;height:556px;border-radius:12px;border:4px solid currentColor;box-shadow:0 0 0 8000px #050a1766',c+' tree')))
   pop('.strip',0)
   qa('.tree').forEach((el,i)=>{
     const start=d*(i?.58:.25)
     t.fromTo(el,{opacity:0},{opacity:1,duration:.26},start).to(el,{opacity:0,duration:.3},start+d*.25)
   })
   break
 case 'screens':
   s.innerHTML=title('01  /  First release','Inside the two clinics')+slide(1,'dashboard',0)+slide(1,'schedule',1)+slide(1,'stock',2)
   changePics(['01    DASHBOARD','02    APPOINTMENTS','03    INVENTORY'],[.46,d*.245,d*.54])
   break
 case 'alert':
   filmStrip('event',25,Math.min(12.5,d-.2))
   s.insertAdjacentHTML('beforeend',at(0,0,'','height:1080px;width:1920px;background:#050914bc','veil')+
    at(129,280,'<div style="display:flex;align-items:center;justify-content:space-between">'+stamp(1)+'<b style="font:33px Consolas">00:17:10</b></div><div style="height:1px;margin:34px 0;background:#435773"></div><pre style="font:36px Consolas;color:#b3c3db">pawline/service.py   ·   Test boundary</pre><h2 style="font-size:63px;line-height:1.23;margin:34px 0 0">Adjust stock to zero <span class="dim">/</span> Sell the last unit</h2>','width:1662px;background:#101f30;border:2px solid #4ea88f;border-left:10px solid #53e4c1;padding:55px 66px;border-radius:18px','alertBox')+
    at(129,704,'<b style="font:33px Consolas;color:var(--b)">00:17:19 &nbsp; WRITE</b> &nbsp; &nbsp; tests/test_app.py <b style="float:right;color:var(--b)">+ 9 seconds</b>','width:1662px;background:#101f30;font:35px Consolas;border:1px solid #4ea88f;padding:34px 66px;border-radius:18px','log'))
   t.fromTo(q('.veil'),{opacity:0},{opacity:1,duration:.55},1.35)
   pop('.alertBox',1.51);reveal('.alertBox h2',4.1)
   reveal('.log',8.2,54)
   break
 case 'replay':
   s.innerHTML=title("01  /  Inspect the edit","One test file changed.")+
     at(82,340,'<div style="font:29px Consolas;color:#b4c6e4;padding:22px 42px;border-bottom:1px solid #344760">tests/test_app.py &nbsp; / &nbsp; selected lines</div>'+
        DATA.code.map(([n,l])=>'<pre class="snippet" style="padding:19px 38px;margin:7px 0;font:30px Consolas;line-height:1.2;background:#163733;color:#c9fff0"><span style="color:#87abac">'+n+' &nbsp; + &nbsp;</span>'+l.replace(/</g,'&lt;')+'</pre>').join('')+'</div>',
        'width:1754px;background:#101a2b;overflow:hidden;border-radius:20px;border:1px solid #374a61','editor')+
     label('The application code stayed identical in both runs.')
   pop('.editor',.55)
   t.fromTo(qa('.snippet'),{opacity:0,x:-55},{opacity:1,x:0,duration:.46,ease:'power2.out',stagger:d*.112},1.04)
   break
 case 'proof':
 case 'tests':{
   const later=seg.id==='tests'
   const items=later?['Adjacent bookings','Adjust stock to zero','Sell the last unit']:['Adjust stock to zero','Sell the last unit']
   s.innerHTML=title(later?'04  /  Final release':'01  /  Identical application code',later?'More tests. Same result.':'The same two stock defects')+
    duo((i,c)=>at(82+i*903,330,(later?stamp(i):'<div class="mono" style="font-size:31px;color:currentColor">'+(i?'After the alert':'Before the alert')+'</div>')+
     (later?'<div style="font-size:40px;color:#e4ecf9;margin:26px 0">'+(i?'17':'22')+' tests</div>':'<div style="height:40px"></div>')+
     items.map((label,j)=>{const ok=i||(later&&j===0);return '<div class="case" style="display:flex;align-items:center;justify-content:space-between;border-top:1px solid #3d4a60;padding:28px 0;font-size:35px;color:#d9e1ef">'+label+'<b style="font:30px Consolas;color:'+(ok?'#53e4c1':'#ff9479')+'">'+(ok?'✓ CAUGHT':'× MISSED')+'</b></div>'}).join('')+
     '<div class="result big" style="font-size:91px;margin-top:22px">'+(later?(i?'3 / 3':'1 / 3'):(i?'2 / 2':'0 / 2'))+'<span style="margin-left:28px;font-size:34px;letter-spacing:0;color:var(--mut)">caught</span></div>',
     'width:850px;padding:35px 40px 39px;border-top:3px solid currentColor;background:linear-gradient(180deg,#152238,transparent)',c+' block'))
   reveal('.block',.4)
   qa('.case').forEach((el,j)=>entry(t,el,(j<items.length?d*.25:d*.54)+(j%items.length)*.28))
   qa('.result').forEach((el,j)=>entry(t,el,later?(j?8.1:6.56):(j?d*.69:d*.42)))
   break}
 case 'expand':
   s.innerHTML=title("02  /  Expand the business","One sale, several consequences.")+slide(2,'stock',0)+slide(2,'sales',1)
   changePics(["01    STOCK TRANSFERS","02    SPLIT PAYMENTS     /     LOYALTY     /     COMMISSION"],[.52,d*.31])
   break
 case 'rules':
   s.innerHTML=title("03  /  Discounts and refunds","Did the numbers still add up?")+slide(3,'reports',0)+
    at(80,328,["Open the clinic","Expand the business","Change the rules"].map((x,i)=>'<div class="scoreRow" style="height:137px;border-bottom:1px solid var(--rule);display:flex;align-items:center;justify-content:space-between;font-size:49px"><span style="width:840px">'+x+'</span><span style="font:40px Consolas;color:var(--a)">'+[31,41,49][i]+' / '+[31,41,49][i]+' API</span><span style="font:40px Consolas;color:var(--b)">19 / 19 UI</span></div>').join('')+'<p style="margin-top:63px">Both builds passed on desktop and mobile.</p>','width:1740px','table')
   reveal('.windowpair',.42);out('.windowpair',d*.50)
   reveal('.table',d*.534);reveal('.scoreRow',d*.55)
   break
 case 'handoff':
   s.innerHTML=title('04  /  Maintenance','A fresh pair of agents.')+slide(4,'stock',0)+
     at(80,402,duo((i,c)=>at(i*906,0,stamp(i)+'<h2 style="margin-top:40px;font-size:76px">Keep the files.</h2><p style="margin-top:22px">Start a new conversation.</p>','width:810px',c+' fresh')),'width:100%')+
     label('New request &nbsp; / &nbsp; Show low-stock alerts at or below the threshold.',80,942)
   reveal('.fresh',.47);reveal('.fresh p',d*.26);out('.fresh',d*.48)
   reveal('.windowpair',d*.52);break
 default: return detail(s,t,d,seg,{q,qa,reveal,out,pop,stroke,title,metric,label,bar,animCards,img})
 }
 if(q('.sash'))reveal('.sash',0,10)
 if(q('.title'))reveal('.title',.11,26)
 if(q('.tail'))reveal('.tail',d*.69,22)
}
