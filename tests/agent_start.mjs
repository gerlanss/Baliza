// Run from a disposable project with both bundles installed beside it.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { execFileSync } from "node:child_process";
const [python, source] = process.argv.slice(2);
const load = path => import(pathToFileURL(resolve("..", path)));
const {Baliza} = await load("opencode/index.mjs");
const {apply} = await load("harness/index.mjs");
const {integrationPrompt} = await load("harness/bridge.mjs");
const root = process.cwd();
const outside = resolve("..");
const subdir = resolve("payments");
const answer = resolve(".baliza/preferences/integracao.txt");
const setChoice = (...args) => JSON.parse(execFileSync(python, [
  "-B", "-m", "baliza", "--root", root, "preference", ...args,
], {cwd:source, encoding:"utf8"}));
const prompt = await integrationPrompt(root);
assert.ok(prompt.includes("Would you like to integrate Baliza into this project?"));
assert.ok(prompt.includes("clear, unconditional reply"));
assert.ok(prompt.includes("Would you like to integrate Baliza"));
assert.ok(prompt.includes("internally record canonical Yes, No or Later"));
assert.ok(Buffer.byteLength(prompt, "utf8") <= 500);
assert.equal(await integrationPrompt(outside), "");

const oc = await Baliza({directory:subdir});
function request(id, role="user") {
  return {info:{role, sessionID:id}, parts:[{type:"text", text:"Sim"}]};
}
async function transform(api, id, messages) {
  if (messages) {
    const before = JSON.stringify(messages);
    await api["experimental.chat.messages.transform"]({}, {messages});
    assert.equal(JSON.stringify(messages), before);
  }
  const system = ["original"];
  await api["experimental.chat.system.transform"]({sessionID:id}, {system});
  assert.equal(system.shift(), "original");
  assert.ok(system.length <= 1);
  return system[0] ?? "";
}
const start = (id, api=oc) => transform(api, id, [request(id)]);
assert.equal(await transform(oc, "one"), ""); // title generation
assert.equal(await start("one"), prompt);
assert.equal(await start("one"), "");
assert.equal(await transform(oc, "one"), "");
const follow = id => transform(oc,id,[request(id), request(id,"assistant"), request(id)]);
await oc.event({event:{type:"session.idle", properties:{sessionID:"one"}}});
assert.equal(await follow("one"), "");
assert.equal(await follow("one"), "");
assert.equal(await follow("resumed"), "");
assert.equal(await start("other", await Baliza({directory:outside})), "");
await oc.event({event:{type:"session.created",properties:{info:{id:"child",parentID:"one"}}}});
assert.equal(await start("child"), "");
assert.equal(await start("tool"), prompt);
const reply = {info:{role:"assistant",sessionID:"tool"},
               parts:[{type:"tool",tool:"question",state:{status:"completed"}}]};
assert.equal(await transform(oc,"tool",[request("tool"),reply]), "");
assert.equal(await transform(oc,"tool",[request("tool"),reply]), "");
assert.equal(await start("pending"), prompt);

let directory = subdir;
const handlers = {};
apply({workingDirectory:{get:()=>directory}, on:(name,fn)=>handlers[name]=fn},
      {enabled:true,sessionId:"active"});
const session = () => ({id:"active",header:{delegationDepth:0}});
async function first(s, turn=1, step=1) {
  const user = {role:"user",source:{kind:"user"},content:[{type:"text",text:"Sim"}]};
  const decision = {kind:"enter", messages:[user]};
  const result = await handlers["agent/pre-step"]({agent:{session:s},turn,step},async()=>decision);
  assert.equal(result.messages[0], user);
  if (result.messages.length === 1) return "";
  assert.equal(result.messages.length, 2);
  assert.equal(result.messages[1].source.kind,"baliza-integration");
  return result.messages[1].content[0].text;
}
const fresh = session();
assert.equal(await first(fresh), prompt);
assert.equal(await first(fresh), "");
assert.equal(await first(session(), 2), "");
assert.equal(await first(session(), 1, 2), "");
assert.equal(await first({id:"unrelated"}), "");
assert.equal(await first({id:"active",header:{delegationDepth:1}}), "");
directory = outside;
assert.equal(await first(session()), "");
directory = root;
assert.ok(!existsSync(answer));
for (const [value,status] of [["Não","no"],["Depois","later"],["Só o mapa","custom"],["Sim","yes"]]) {
  assert.equal(setChoice("--answer",value).status,status);
  assert.equal(await first(session()), "");
  assert.equal(await start(status), "");
  assert.equal(await follow("pending"), "");
  assert.equal(setChoice().answer, value);
  if (status==="no" || status==="later") assert.ok(!existsSync(resolve(".baliza")));
}
assert.equal(setChoice("--reset").status,"ask");
assert.equal(await first(session()), prompt);
assert.equal(await start("reset"), prompt);
assert.ok(!existsSync(answer));
