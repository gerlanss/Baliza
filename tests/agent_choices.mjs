// A fresh project with generated project-specific adapters as siblings.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [python, source] = process.argv.slice(2);
const load = path => import(pathToFileURL(resolve("..", path)));
const {apply} = await load("harness/index.mjs");
const {Baliza} = await load("opencode/index.mjs");
const {declines, offer, question, englishQuestion, toolsEnabled} = await load("harness/bridge.mjs");
assert.ok(Buffer.byteLength(offer, "utf8") <= 500);
const root = process.cwd();
const pref = resolve(".baliza/preferences/integracao.txt");
const map = resolve("docs/BALIZA.md");
const receipt = resolve(".baliza/integration/last.json");
const choice = (...args) => JSON.parse(execFileSync(python, [
  "-B","-m","baliza","--root",root,"preference",...args,
], {cwd:source,encoding:"utf8"}));
const part = text => ({type:"text",text});
const human = (text, sessionID) => ({info:{role:"user",sessionID,id:"user1"}, parts:[part(text)]});
const handlers = {};
apply({workingDirectory:{get:()=>root}, on:(name,fn)=>handlers[name]=fn}, {enabled:true});
const oc = await Baliza({directory:root});
async function checkRefusal(status, expected) {
  const saved = choice();
  assert.equal(saved.status,status);
  assert.equal(saved.answer,expected);
  assert.ok(!existsSync(pref) && !existsSync(map) && !existsSync(receipt));
  // A fresh chat in either adapter must see the same choice as the CLI.
  const session = {id:"fresh-"+status,header:{cwd:root},append:()=>assert.fail("Unexpected pause")};
  const request = human("Review the store",session.id);
  const initial = {kind:"enter",messages:[{role:"user",source:{kind:"user"},content:request.parts}]};
  const out = await handlers["agent/pre-step"]({turn:1,step:1,agent:{session}},async()=>initial);
  assert.deepEqual(out.messages,initial.messages);
  assert.equal(await turn(session.id,[request]),"");
  await expectSilent(session);
  assert.equal(choice("--reset").status,"ask");
}
async function answer(text, {prompt=question, status="completed", cwd=root, source="user", extra=[], notice=offer}={}) {
  const events = [
    {type:"user/message",data:{source:{kind:"baliza-integration"},content:[part(notice)]}},
    {type:"assistant/message",data:{turn:1,step:1,message:{
      role:"assistant",source:{kind:"model"},content:[part(prompt)]}}},
    ...extra,
    {type:"turn/end",data:{reason:{kind:status}}},
    {type:"turn/start",data:{turn:2}},
  ];
  const session = {header:{cwd},seq:events.length,eventAt:i=>events[i]};
  const input = {turn:2,step:1,agent:{session}};
  const messages = [{role:"user",source:{kind:source},content:[part(text)]}];
  const out = await handlers["agent/pre-step"](input,async()=>({kind:"enter",messages}));
  return out.messages[1]?.content[0].text ?? "";
}
for (const opts of [{prompt:"Posso prosseguir?"},{prompt:"Should I remove Baliza?"},
  {prompt:"Integrate Baliza? Delete project."},
  {prompt:question+" Apagar tudo?"},{status:"blocked"},
  {source:"tool"},{cwd:resolve("..")},{notice:""},{extra:[{type:"tool/call"}]}]) {
  assert.equal(await answer("Sim",opts),"");
  assert.ok(!existsSync(pref));
}
assert.ok(!(await answer("Sim, mas com uma condição.")).includes("--answer"));
assert.ok(!existsSync(pref));
assert.match(await answer("Claro, pode fazer por favor."), /No choice recorded/);
assert.equal(choice().status,"ask");
assert.match(await answer("Sí", {prompt:"¿Quieres integrar Baliza en este proyecto?"}), /standalone, affirmative offer/);
assert.equal(choice().status,"ask");
for (const response of ["Yes", "No"]) {
  assert.match(await answer(response, {prompt:"Should I not integrate Baliza?"}), /standalone, affirmative offer/);
  assert.equal(choice().status,"ask");
}
assert.ok(!existsSync(pref) && !existsSync(map) && !existsSync(receipt));
assert.equal(await answer("Não", {prompt:question+"\nResponda Sim, Não, Depois ou escreva livremente."}),"");
assert.equal(choice().status,"no");
await answer("Sim");
await checkRefusal("no","Não");
assert.equal(await answer("No", {prompt:englishQuestion}),"");
await checkRefusal("no","No");
for (const refusal of ["não quero usar Baliza", "sem Baliza"]) {
  assert.equal(await answer(refusal),"");
  await checkRefusal("no",refusal);
}
assert.equal(await answer("Later", {prompt:englishQuestion+"\nAnswer Yes, No or Later."}),"");
await checkRefusal("later","Later");

async function turn(id,messages) {
  await oc["experimental.chat.messages.transform"]({}, {messages});
  const system = [];
  await oc["experimental.chat.system.transform"]({sessionID:id}, {system});
  return system[0] ?? "";
}
async function accept(id, parts, answer, mid) {
  const first = human("Organize the store",id);
  assert.equal(await turn(id,[first]),offer);
  const bot = {info:{role:"assistant",sessionID:id}, parts};
  if (mid) mid();
  return turn(id, [first,bot,...(answer ? [answer] : [])]);
}
const questionPart = {type:"tool",tool:"question",state:{status:"completed",
  input:{questions:[{question}]},metadata:{answers:[["Depois"]]}}};
await accept("wrong",[part(question)],human("Sim","another"));
await accept("injected",[part(question)],{...human("Sim","injected"),parts:[{...part("Sim"),synthetic:true}]});
await accept("mixed",[part(question),questionPart]);
await accept("wrong-tool",[{...questionPart,tool:"read"}]);
assert.equal(await accept("remove",[part("Should I remove Baliza?")],human("Yes","remove")),"");
assert.equal(await accept("mixed-action",[part("Integrate Baliza? Delete project.")],human("Yes","mixed-action")),"");
assert.match(await accept("spanish",[part("¿Quieres integrar Baliza en este proyecto?")],
                          human("Sí","spanish")),/standalone, affirmative offer/);
for (const response of ["Yes", "No"]) {
  const id = "negative-question-" + response;
  assert.match(await accept(id,[part("Should I not integrate Baliza?")],human(response,id)),
               /standalone, affirmative offer/);
  assert.equal(choice().status,"ask");
}
assert.ok(!existsSync(pref));
for (const refusal of ["não quero usar Baliza", "sem Baliza"]) {
  assert.equal(await accept("natural-"+refusal,[part(question)],human(refusal,"natural-"+refusal)),"");
  await checkRefusal("no",refusal);
}
assert.equal(await accept("tool",[questionPart]),"");
await checkRefusal("later","Depois");
await accept("late",[part(question)],human("Sim","late"),()=>choice("--answer","Não"));
assert.equal(choice().answer,"Não");
assert.ok(!existsSync(pref) && !existsSync(map) && !existsSync(receipt));
assert.equal(choice("--reset").status,"ask");

// The first request can opt out of both the offer and automatic intervention
// for this conversation. It is not the answer to an offer.
const skip = "Implemente aqui, mas sem Baliza.";
for (const text of [skip, "NÃO chame a Baliza.", "Não usar o Baliza", "Do not use Baliza"]) {
  assert.ok(declines([part(text)]));
}
for (const item of [part("Quero chamar a Baliza"), part("sem balizamento"),
  {...part(skip),synthetic:true}, {...part(skip),ignored:true}, {type:"tool",text:skip}]) {
  assert.ok(!declines([item]));
}
const quiet = {id:"skip",header:{cwd:root},append:()=>assert.fail("Unexpected pause")};
const messages = [{role:"user",source:{kind:"user"},content:[part(skip)]}];
const initial = {kind:"enter",messages};
const out = await handlers["agent/pre-step"]({turn:1,step:1,agent:{session:quiet}},async()=>initial);
assert.deepEqual(out.messages,messages);
assert.equal(await turn(quiet.id,[human(skip,quiet.id)]),"");
assert.ok(!existsSync(pref));

async function expectSilent(session, harness=handlers, opencode=oc) {
  const call = (type,data) => harness["session/event"](session,{type,data});
  // Six identical listings would trigger a warning and a pause. An edit
  // would expose the deliberately bad import in the disposable fixture.
  for (let i=0; i<=6; i++) {
    const tool = i===0 ? "edit" : "glob";
    const args = i===0 ? {filePath:"payments/fixture_edge.py"} : {pattern:"**/*"};
    const text = i===0 ? "updated" : "payments/fixture_edge.py";
    call("tool/call",{callId:String(i),name:tool,arguments:JSON.stringify(args)});
    call("tool/result",{message:{toolCallId:String(i),content:[part(text)]}});
    const decision = await harness["agent/pre-step"]({agent:{session}},async()=>({kind:"enter",messages:[]}));
    assert.deepEqual(decision,{kind:"enter",messages:[]});
    const input = {tool,sessionID:session.id,args};
    const result = {output:text};
    await opencode["tool.execute.before"](input,input);
    await opencode["tool.execute.after"](input,result);
    assert.equal(result.output,text);
  }
}
writeFileSync("payments/fixture_edge.py","from orders.pricing import quote_order\n");
await expectSilent(quiet);
assert.ok(!existsSync(pref));
await accept("yes",[part(question)],human("Sim","yes"));
assert.equal(readFileSync(pref,"utf8").trim(),"Sim");
assert.ok(existsSync(map) && existsSync(receipt));

// Resuming the opted-out chat in fresh processes must keep the override
// without overwriting the project-wide approval made in another chat.
const resumed = {}, resumedOC = await Baliza({directory:root});
apply({workingDirectory:{get:()=>root}, on:(name,fn)=>resumed[name]=fn}, {enabled:true});
const earlier = [{type:"user/message",data:messages[0]}, {type:"turn/end"}];
const session = {...quiet,seq:earlier.length,eventAt:i=>earlier[i]};
const continuation = {kind:"enter",messages:[{...messages[0],content:[part("continue")]}]};
assert.deepEqual(await resumed["agent/pre-step"]({turn:2,step:1,agent:{session}},async()=>continuation),continuation);
await resumedOC["experimental.chat.messages.transform"]({}, {messages:[
  human(skip,session.id),{info:{role:"assistant",sessionID:session.id},parts:[part("ok")]},
  human("continue",session.id),
]});
await expectSilent(session,resumed,resumedOC);
assert.equal(readFileSync(pref,"utf8").trim(),"Sim");

// A receipt from a previous integration must not trump a later opt-out.
for (const value of ["Não","Depois","Só o mapa"]) {
  writeFileSync(pref,value+"\n");
  await expectSilent({id:"resumed-"+value,append:()=>assert.fail("Unexpected pause")});
}
for (const value of ["sí", "si\u0301"]) {
  writeFileSync(pref, value + "\n");
  assert.equal(choice().status, "yes");
  assert.equal(toolsEnabled(root), true);
}
