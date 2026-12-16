function detail(s,t,d,seg,h){
 const {q,qa,reveal,out,pop,stroke,title,metric,label,bar,animCards,img}=h
 function item(i,j,txt,kind=0){
  return at(92+i*895,445+j*130,txt,'border-top:1px solid #3d4d65;width:818px;padding:32px 0;font-size:40px;font-weight:580;color:'+(kind?'#ff9479':'#53e4c1'),(i?'b':'a')+' status line'+j)
 }
 function keys(r){return '<span style="font:29px Consolas;color:#b6c4db">'+r+'</span>'}
 const dot='<span style="display:inline-block;width:15px;height:15px;border-radius:50%;background:currentColor;margin:0 24px 7px 0"></span>'
 switch(seg.id){
 case 'code':{
   const code=DATA.links.split('] ')[1].split(' | ')
   const names=code[0].replace('Uses ','').split(', ').concat([code[1].replace('Tests ','')])
   s.innerHTML=title('04  /  At handoff','What the next agent sees')+
   at(82,316,'<div style="padding:26px 38px;font:31px Consolas;color:var(--b);border-bottom:1px solid var(--rule)">B &nbsp; / &nbsp; app.py &nbsp; / &nbsp; Line 1</div><pre style="font:28px Consolas;color:#90bba9;padding:48px 37px 56px;white-space:pre-wrap">'+DATA.links+'</pre>','width:1750px;border:1px solid #36546a;background:#0a1423;border-radius:18px','entryfile')+
   '<svg class="abs" style="left:0;top:0" width="1920" height="980">'+names.map((v,i)=>'<path class="connector" d="M960 517 V580 H'+(368+i*586)+' V690" fill="none" stroke="#53e4c1" stroke-width="4"/>').join('')+'</svg>'+
   names.map((v,i)=>at(82+i*590,678,'<div class="tag" style="font-size:21px;color:#78d6c7">'+['01 / Database','02 / Business rules','03 / Tests'][i]+'</div><div style="margin-top:18px;font:38px Consolas">'+v+'</div>','width:568px;border-top:3px solid var(--b);background:#162737;padding:34px 30px;border-radius:0 0 14px 14px','file')).join('')+
   label('Three source files had navigation notes like this one.')
   reveal('.entryfile',.5)
   qa('.connector').forEach((p,i)=>{
     let n=p.getTotalLength()
     t.fromTo(p,{strokeDasharray:n,strokeDashoffset:n},{strokeDashoffset:0,duration:.68},d*(.25+i*.103))
     entry(t,qa('.file')[i],d*(.25+i*.103)+.5,20)
   })
   break}
 case 'read':
   s.innerHTML=title("04  /  Before the first save","How much did they read?")+
     duo((i,c)=>metric(i,i?'78':'0','Source read requests'))+
     duo((i,c)=>at(96+i*906,792,'<span style="font:30px Consolas;color:#b2c0d4">First local test run</span> <b style="margin-left:28px;font-size:35px;color:'+(i?'#53e4c1':'#ff9479')+'">'+(i?'Passed':'Failed')+'</b>','','unit'))+
     label('File listings are separate. Repeated reads count each time.')
   pop('.metric',.5);qa('.number').forEach((el,i)=>entry(t,el,i?d*.50:d*.17,60))
   reveal('.unit',d*.70);break
 case 'migration':
   s.innerHTML=title('04  /  Upgrade check','Could existing customers sign in?')+
     duo((i,c)=>at(92+i*895,352,stamp(i),'',c)+
     item(i,0,dot+keys('Fresh install')+'<b style="float:right">Passed</b>')+
     item(i,1,dot+keys('Original account')+'<b style="float:right">'+(i?'Passed':'Access check failed')+'</b>',!i)+
     item(i,2,dot+keys('Upgrade + refund')+'<b style="float:right">'+(i?'Passed':'Passed after fix')+'</b>'))+
     label('The upgrade check carried the original clinic database through all four versions.')
   reveal('.stamp',.56);reveal('.line0',.94);reveal('.line1',d*.44);reveal('.line2',d*.718);break
 case 'changes':
   s.innerHTML=title('04  /  Maintenance','How much code changed?')+
     '<div class="edits">'+duo((i,c)=>bar(122,358+i*226,i?'111 lines':'2,533 lines',i?4.38:100,c,i))+'</div>'+
     '<div class="time" style="position:absolute;inset:0;background:transparent">'+duo((i,c)=>bar(122,358+i*226,i?'08:08':'47:00',i?17.3:100,c,i))+'</div>'+
     label('Production lines added and removed since release three.').replace('tail','linesNote')+
     label('From handoff to last submission, including review and repair time.').replace('tail','timeNote')+
     at(78,170,'Time to deliver','font-weight:670;color:white;font-size:83px;letter-spacing:-3.4px;line-height:1.02','timeTitle')
   reveal('.edits,.linesNote',.5)
   qa('.edits .fill').forEach((el,i)=>t.fromTo(el,{scaleX:0},{scaleX:1,duration:1,ease:'power3.out'},d*(i?.355:.145)))
   out('.edits,.linesNote,.title',8.22)
   reveal('.time,.timeNote,.timeTitle',8.64)
   qa('.time .fill').forEach((el,i)=>t.fromTo(el,{scaleX:0},{scaleX:1,duration:1,ease:'power3.out'},i?11:9.25))
   break
 case 'size':
   s.innerHTML=title('04  /  Inside the code','More code, shorter functions')+
    duo((i,c)=>at(82+i*903,345,stamp(i)+'<div style="margin:34px 0 58px">'+keys('Production lines')+
    '<h2 style="margin-top:10px;color:white">'+(i?'1,899':'1,493')+'</h2></div>'+
    '<div style="padding-top:40px;border-top:1px solid #384a62">'+keys('Longest Python function')+
    '<div class="big longest" style="font-size:123px;margin:10px 0 23px">'+(i?'125':'317')+'<span style="font-size:43px;letter-spacing:0"> lines</span></div></div>'+
    '<div class="meterbar" style="width:'+(i?'39.43':'100')+'%;height:20px;background:currentColor;border-radius:7px;transform-origin:left"></div>',
    'width:832px',c+' dims'))
   reveal('.dims',.52)
   qa('.longest').forEach((el,i)=>{
    entry(t,el,i?4.86:9.12)
    t.fromTo(qa('.meterbar')[i],{scaleX:0},{scaleX:1,ease:'power3.out',duration:.83},i?4.86:9.12)
   })
   break
 case 'meter':
   s.innerHTML=title("Text model  /  All four phases","Development tokens")+
    duo((i,c)=>at(86+i*904,326,stamp(i)+'<div class="big" style="font-size:112px;padding:30px 0;letter-spacing:-5px">'+(i?'2,570,324':'4,673,619')+'</div>'+
    ['Input','Output','Cache reads included in input'].map((k,j)=>'<div class="meterline" style="border-top:1px solid #334359;padding:20px 0;display:flex;align-items:center;justify-content:space-between"><span style="font-size:29px;color:var(--mut)">'+k+'</span><b style="font:35px Consolas;color:var(--ink)">'+[['4,502,081','171,538','4,236,751'],['2,481,042','89,282','2,300,269']][i][j]+'</b></div>').join(''),
      'width:830px',c+' use'))+
    at(82,842,'<span style="font:600 50px Segoe UI;color:var(--b)">45% fewer</span> &nbsp; &nbsp; Planning, code, documentation, testing and repairs','font-size:34px;color:#c8d3e6','subtotal')
   reveal('.use',.44);pop('.use .big',1.1);pop('.subtotal',d*.24)
   qa('.meterline').forEach((el,j)=>entry(t,el,d*(.39+(j%3)*.125),14));break
 case 'price':
   s.innerHTML=title("Cost breakdown  /  Estimated USD","Separating the image charge")+
    at(84,306,img('dog.png','width:100%;height:100%;object-fit:cover;object-position:center;')+at(22,523,'Generated by B','color:white;background:#08182dd9;padding:12px 25px;font:25px Consolas;border-radius:30px'),'border-radius:20px;overflow:hidden;width:604px;height:604px;border:1px solid #466176','pic')+
    at(778,327,duo((i,c)=>at(415+321*i,0,stamp(i),'transform:scale(.84);transform-origin:left;width:385px',c))+
      [['All charges','$1.40115','$0.83106'],['Image generation','$0.00000','$0.04371'],['Development','$1.40115','$0.78735']].map((r,j)=>at(0,100+j*133,
        '<span style="display:inline-block;width:410px">'+r[0]+'</span><b class="a" style="display:inline-block;width:320px;font:42px Consolas">'+r[1]+'</b><b class="b" style="font:42px Consolas">'+r[2]+'</b>',
        'width:1060px;padding:32px 1px;border-top:1px solid #41546f;font-size:38px','charge')).join(''),'width:1080px','pricing')+
    at(780,871,'Image generation was optional for both agents.','font-size:32px;color:var(--mut)','tail')
   pop('.pic',.3);t.fromTo(q('.pic img'),{scale:1.065},{scale:1,duration:d-.6,ease:'none'},.52)
   reveal('.pricing',.7)
   qa('.charge').forEach((el,j)=>entry(t,el,[.98,d*.32,d*.705][j]));break
 case 'curve':drawCost(s,t,d);break
 case 'close':
   s.innerHTML=tag("Baliza Lab  /  What we observed")+
    at(81,229,'One run.<br><span class="b">One traceable change.</span>','font-size:118px;line-height:1.05;letter-spacing:-5px','big finalTitle')+
    at(88,547,'A single pair of builds cannot establish a general productivity gain.','font-size:39px;line-height:1.3;color:#c5d0e3','limit')+
    at(88,702,['1 reminder','1 test added','2 regressions caught'].map((txt,j)=>'<span class="strong" style="font-size:51px;font-weight:620;letter-spacing:-1.35px;color:'+(j===2?'#53e4c1':'#f1f4fa')+'">'+(j?'<b style="color:#6f82a4;padding:0 52px">→</b>':'')+txt+'</span>').join(''),'width:1730px')+
    label("Pawline &nbsp; / &nbsp; Four releases &nbsp; · &nbsp; Independent checks &nbsp; · &nbsp; Synthetic narration")
   reveal('.finalTitle',.25);reveal('.limit',1.14);qa('.strong').forEach((el,i)=>{el.style.display='inline-block';entry(t,el,d*(.415+i*.136),28)})
   break
 }
 if(q('.sash'))reveal('.sash',0,10)
 if(q('.title'))reveal('.title',.11,26)
 if(q('.tail'))reveal('.tail',d*.69,22)
}
