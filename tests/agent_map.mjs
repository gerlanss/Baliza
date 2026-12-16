// Drive both installed adapters with real files and simulated native events.
import assert from "node:assert/strict";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const load = path => import(pathToFileURL(resolve(process.argv[2], path)));
const { apply } = await load("harness.mjs");
const { Baliza } = await load("opencode.mjs");
const handlers = {};
const directory = process.cwd();
const session = {id:"map", header:{cwd:directory}};
apply({workingDirectory:{get:()=>directory}, on:(key, fn)=>handlers[key]=fn}, {enabled:true});
const send = (type, data) => handlers["session/event"](session, {type, data});
const map = () => readFileSync("docs/BALIZA.md", "utf8");
const edit = () => {
  send("tool/call", {callId:"a",name:"write",arguments:{}});
  send("tool/result", {message:{toolCallId:"a",content:[{type:"text",text:"ok"}]}});
};
const finish = kind => send("turn/end", {reason:{kind}});
const first = map();
// The compact map lists one entry per folder. Use a separate folder so
// another file at the project root cannot hide this test's evidence.
mkdirSync("warehouse");
writeFileSync("warehouse/inventory.py","def stock(): return 0\n");
edit();
await finish("aborted");
assert.equal(map(), first);
edit();
edit();
assert.equal(map(), first);
assert.equal(await finish("completed"), undefined);
assert.match(map(), /inventory\.py/);
mkdirSync("ui");
writeFileSync("ui/orders.js","export function total() {return 0;}\n");
await finish("completed");
assert.doesNotMatch(map(), /orders\.js/);

const oc = await Baliza({directory});
const sessionID = "web";
const args = {tool:"edit",sessionID};
const result = {output:"preserved"};
const idle = () => oc.event({event:{type:"session.idle", properties:{sessionID}}});
await oc["tool.execute.after"](args, result);
assert.equal(result.output, "preserved");
assert.doesNotMatch(map(), /orders\.js/);
await idle();
assert.match(map(), /orders\.js/);
const second = map();
writeFileSync("late.py","def late(): pass\n");
await oc.event({event:{type:"session.status", properties:{sessionID,status:{type:"idle"}}}});
assert.equal(map(), second);
await oc["tool.execute.after"](args, result);
edit();
writeFileSync(".baliza/preferences/integracao.txt","No\n");
await idle();
await finish("completed");
assert.equal(map(), second);
