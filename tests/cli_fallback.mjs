// Run against a temporary user installation and a disposable project.
import assert from "node:assert/strict";
import {pathToFileURL} from "node:url";
import {join} from "node:path";
import {mkdirSync, readdirSync, writeFileSync} from "node:fs";
const [native, root] = process.argv.slice(2);
const load = name => import(pathToFileURL(join(native,name)));
const {cliFallback,integrationPrompt,missingCli,offer,submitChoice,toolsEnabled} = await load("bridge.mjs");
const {apply} = await load("harness.mjs");
const {Baliza} = await load("opencode.mjs");
const command = {command:"baliza sync --apply"};
const notFound = "[stderr]\nbaliza : O termo 'baliza' não é reconhecido.\nCommandNotFoundException\n[exit code: 1]";
const hint = cliFallback();
assert.ok(hint.includes("baliza.cmd"));
assert.ok(hint.includes("''"),"PowerShell apostrophe is escaped");
assert.ok(missingCli("pwsh",JSON.stringify(command),notFound));
assert.ok(missingCli("bash",command,"/bin/bash: baliza: command not found"));
for (const [tool,args,output] of [
  ["read",command,notFound],
  ["pwsh",{command:"echo baliza"},notFound],
  ["pwsh",{command:"baliza sync --apply"},"normal output"],
  ["pwsh",command,"permission denied"],
  ["pwsh","malformed",notFound],
]) assert.equal(missingCli(tool,args,output),false);
const events={};
const session={id:"live"};
apply({workingDirectory:{get:()=>root},on:(name,fn)=>events[name]=fn},{enabled:true});
const send=(type,data)=>events["session/event"](session,{type,data});
const oc=await Baliza({directory:root});
const step=()=>events["agent/pre-step"]({agent:{session}},async()=>({kind:"enter",messages:[]}));
async function checkHint(callId,expected) {
  send("tool/call",{callId,name:"pwsh",arguments:JSON.stringify(command)});
  send("tool/result",{message:{toolCallId:callId,isError:false,content:[{type:"text",text:notFound}]}});
  const output = await step();
  const reply={output:notFound};
  await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},reply);
  if (expected) {
    assert.ok(output.messages.some(x=>x.content[0].text.includes(hint)));
    assert.ok(reply.output.includes(hint));
  } else {
    assert.deepEqual(output.messages,[]);
    assert.equal(reply.output,notFound);
  }
}
async function nextTurn() {
  send("turn/end");
  await oc.event({event:{type:"session.idle",properties:{sessionID:"one"}}});
}
await checkHint("pending",false);
assert.ok((await submitChoice(root,"Sim")).includes(hint));
await checkHint("approved",true);
assert.deepEqual((await step()).messages,[]);
await checkHint("repeated",false);
await nextTurn();
await checkHint("new-turn",true);
await nextTurn();
const pref=join(root,".baliza/preferences/integracao.txt");
writeFileSync(pref,"Não\n");
await checkHint("revoked",false);
writeFileSync(pref,"Sim\n");
await checkHint("restored",true);
const unrelated={output:"permission denied"};
await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},unrelated);
assert.equal(unrelated.output,"permission denied");
for (const answer of ["Não","Depois"]) {
  const folder=join(root,answer);
  mkdirSync(folder);
  assert.equal(await integrationPrompt(folder),offer);
  assert.equal(await submitChoice(folder,answer),"");
  assert.equal(await integrationPrompt(folder),"");
  assert.equal(toolsEnabled(folder),false);
  assert.deepEqual(readdirSync(folder),[]);
}
const neighbor=join(root,"Another store");
mkdirSync(neighbor);
assert.equal(await integrationPrompt(neighbor),offer);
assert.deepEqual(readdirSync(neighbor),[]);
assert.ok((await submitChoice(neighbor,"Yes")).includes(hint));
assert.equal(toolsEnabled(neighbor),true);
