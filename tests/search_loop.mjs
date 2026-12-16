// Run from the checkout, with both generated bundles in its parent directory.
import assert from "node:assert/strict";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
const load = name => import(pathToFileURL(resolve("..", name)));
const {Baliza} = await load("opencode/index.mjs");
const {apply} = await load("harness/index.mjs");
const {notice, missed, probe} = await load("opencode/search-loop.mjs");
const root = process.cwd();
const outside = resolve("..");
const empty = "No files found";
const absent = "private-fixture-name";

assert.ok(Buffer.byteLength(notice) <= 300);
assert.ok(!notice.includes(absent));
assert.equal(missed(probe("read"), empty), false);
assert.equal(missed(probe("read"), "<path>folder</path>\n<type>directory</type>\n<entries>\n\n(0 entries)\n</entries>"), true);
assert.equal(missed(probe("read"), empty, null, {code:"FS_NOT_FOUND"}), true);
assert.equal(missed(probe("grep"), "No matches found", {total:5}), false);
assert.equal(missed(probe("glob"), empty, {count:0,truncated:true}), false);
assert.equal(missed(probe("glob"), empty, null, {code:"SEARCH_FAILED"}), false);
assert.equal(missed(probe("bash"), empty), false);

const hooks = await Baliza({directory:root});
async function search(sessionID, tool, pattern=absent, text=empty, api=hooks) {
  const out = {output:text};
  await api["tool.execute.after"]({tool, sessionID, args:{pattern}}, out);
  assert.ok(out.output === text || out.output === text + "\n\n" + notice);
  return out.output !== text;
}
const external = await Baliza({directory:outside});
for (let i=0; i<112; i++) {
  const tool = i % 2 ? "grep" : "glob";
  assert.equal(await search("A", tool), i===3);
  assert.equal(await search("B", tool, "different-"+i), i===5);
  assert.equal(await search("A", tool, absent, empty, external), false);
  assert.equal(await search(undefined, tool), false);
}
assert.equal(await search("A", "grep", absent, "src/file.ts:3: found"), false);
for (let i=0; i<3; i++) assert.equal(await search("A", "glob"), i===2);
await hooks.event({event:{type:"session.idle", properties:{sessionID:"A"}}});
for (let i=0; i<3; i++) assert.equal(await search("A", "glob"), i===2);
assert.equal(await search("B", "grep"), false);

let directory = root;
const handlers = {};
const ctx = {workingDirectory:{get:()=>directory}, on:(name,fn)=>handlers[name]=fn};
apply(ctx,{enabled:false});
assert.deepEqual(handlers,{});
apply(ctx,{enabled:true,sessionId:"A"});
const a = {id:"A"}, b = {id:"B"};
const send = (session,type,data) => handlers["session/event"](session,{type,data});
function call(session, callId, name="glob") {
  send(session, "tool/call", {callId, name, arguments:JSON.stringify({pattern:absent})});
}
function result(session, toolCallId, total=0) {
  send(session, "tool/result", {message:{toolCallId, content:[{type:"text",text:empty}]}, meta:{total}});
}
async function step(session, messages=[]) {
  const out = await handlers["agent/pre-step"]({agent:{session}}, async()=>({kind:"enter",messages}));
  const extra = out.messages.slice(messages.length);
  assert.ok(extra.length <= 1);
  if (extra.length) assert.equal(extra[0].source.kind,"baliza-alert");
  return extra[0]?.content[0]?.text;
}
for (let i=0; i<10; i++) {
  for (const session of [a,b]) {
    call(session,"id-"+i,i%2?"glob":"grep");
    result(session,"id-"+i);
    assert.equal(await step(session), session===a && i===3 ? notice : undefined);
    assert.equal(await step(session),undefined);
  }
}
function batch() {
  for (const id of ["x","y","z"]) call(a,id);
  for (const id of ["y","z","x"]) result(a,id);
}
send(a,"turn/end");
batch();
assert.equal(await step(a),notice);
send(a,"turn/end");
batch();
call(a,"hit");
result(a,"hit",1);
assert.equal(await step(a),undefined);
batch();
assert.equal(await step(a,[{source:{kind:"user"}}]),undefined);
assert.equal(await step(a),undefined);
batch();
directory = outside;
assert.equal(await step(a),undefined);
directory = root;
assert.equal(await step(a),undefined);
batch();
assert.equal(await step(a),notice);
