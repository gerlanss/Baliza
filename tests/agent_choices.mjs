// A fresh project with generated project-specific adapters as siblings.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [python, source] = process.argv.slice(2);
const load = path => import(pathToFileURL(resolve("..", path)));
const {apply} = await load("harness/index.mjs");
const {Baliza} = await load("opencode/index.mjs");
const {offer, question} = await load("harness/bridge.mjs");
const root = process.cwd();
const pref = resolve(".baliza/preferences/integracao.txt");
const map = resolve("docs/BALIZA.md");
const receipt = resolve(".baliza/integration/last.json");
const choice = (...args) => execFileSync(python, [
  "-B","-m","baliza","--root",root,"preference",...args,
], {cwd:source});
const part = text => ({type:"text",text});
const human = (text, sessionID) => ({info:{role:"user",sessionID,id:"user1"}, parts:[part(text)]});
const handlers = {};
apply({workingDirectory:{get:()=>root}, on:(name,fn)=>handlers[name]=fn}, {enabled:true});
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
for (const opts of [{prompt:"Posso prosseguir?"},{prompt:question+" Apagar tudo?"},{status:"blocked"},
  {source:"tool"},{cwd:resolve("..")},{notice:""},{extra:[{type:"tool/call"}]}]) {
  assert.equal(await answer("Sim",opts),"");
  assert.ok(!existsSync(pref));
}
assert.ok(!(await answer("Sim, mas com uma condição.")).includes("--answer"));
assert.ok(!existsSync(pref));
assert.ok((await answer("Não", {prompt:question+"\nResponda Sim, Não, Depois ou escreva livremente."})).includes("salva"));
assert.equal(readFileSync(pref,"utf8").trim(),"Não");
await answer("Sim");
assert.equal(readFileSync(pref,"utf8").trim(),"Não");
assert.ok(!existsSync(map));
choice("--reset");

const oc = await Baliza({directory:root});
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
assert.ok(!existsSync(pref));
await accept("tool",[questionPart]);
assert.equal(readFileSync(pref,"utf8").trim(),"Depois");
assert.ok(!existsSync(map));
choice("--reset");
await accept("late",[part(question)],human("Sim","late"),()=>choice("--answer","Não"));
assert.equal(readFileSync(pref,"utf8").trim(),"Não");
assert.ok(!existsSync(map));
choice("--reset");
await accept("yes",[part(question)],human("Sim","yes"));
assert.equal(readFileSync(pref,"utf8").trim(),"Sim");
assert.ok(existsSync(map) && existsSync(receipt));
