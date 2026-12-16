// Run against a temporary user installation and a disposable project.
import assert from "node:assert/strict";
import {pathToFileURL} from "node:url";
import {join} from "node:path";
import {mkdirSync} from "node:fs";
const [native, root] = process.argv.slice(2);
const load = name => import(pathToFileURL(join(native,name)));
const {cliFallback,missingCli,submitChoice} = await load("bridge.mjs");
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
send("tool/call",{callId:"1",name:"pwsh",arguments:JSON.stringify(command)});
send("tool/result",{message:{toolCallId:"1",isError:false,content:[{type:"text",text:notFound}]}});
const output = await events["agent/pre-step"]({agent:{session}},async()=>({kind:"enter",messages:[]}));
assert.ok(output.messages.some(x=>x.content[0].text.includes(hint)));
const next = await events["agent/pre-step"]({agent:{session}},async()=>({kind:"enter",messages:[]}));
assert.ok(!next.messages.length);
send("tool/call",{callId:"2",name:"pwsh",arguments:JSON.stringify(command)});
send("tool/result",{message:{toolCallId:"2",isError:false,content:[{type:"text",text:notFound}]}});
const repeated = await events["agent/pre-step"]({agent:{session}},async()=>({kind:"enter",messages:[]}));
assert.ok(!repeated.messages.some(x=>x.content[0].text.includes(hint)));
const oc=await Baliza({directory:root});
const reply={output:notFound};
await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},reply);
assert.ok(reply.output.includes(hint));
const again={output:notFound};
await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},again);
assert.equal(again.output,notFound);
await oc.event({event:{type:"session.idle",properties:{sessionID:"one"}}});
await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},again);
assert.ok(again.output.includes(hint));
const unrelated={output:"permission denied"};
await oc["tool.execute.after"]({tool:"bash",sessionID:"one",args:command},unrelated);
assert.equal(unrelated.output,"permission denied");
const yes = join(root,"yes"), no = join(root,"no");
mkdirSync(yes); mkdirSync(no);
assert.ok((await submitChoice(yes,"Sim")).includes(hint));
assert.ok(!(await submitChoice(no,"Não")).includes(hint));
