import { randomUUID } from "node:crypto";
import { inProject, inspect } from "./bridge.mjs";

export const inject=["workingDirectory"];
export function apply(ctx,config) {
  if (config?.enabled!==true) return;
  const sessions=new WeakMap();
  ctx.on("session/event",(session,entry)=>{
    if (typeof session!=="object" || session===null) return;
    const directory=ctx.workingDirectory.get(session);
    if (!inProject(directory) || (config.sessionId && config.sessionId!==session.id)) {
      sessions.delete(session);
      return;
    }
    if (entry?.type==="turn/end") sessions.delete(session);
    if (entry?.type==="tool/result") sessions.set(session,directory);
  });
  ctx.on("agent/pre-step",async (input,next)=>{
    const decision=await next();
    const session=input.agent?.session;
    const path=sessions.get(session);
    if (path===undefined || input.signal?.aborted || decision.kind!=="enter") return decision;
    sessions.delete(session);
    if (!inProject(ctx.workingDirectory.get(session)) || !Array.isArray(decision.messages) ||
        decision.messages.some(x=>x.source?.kind==="user")) return decision;
    const note=await inspect(path, session.id);
    if (!note || input.signal?.aborted) return decision;
    return {...decision,messages:[...decision.messages,{
      id:randomUUID(), role:"user",
      source:{kind:"baliza-alert",form:"notice",summary:"Baliza · revisão da arquitetura"},
      content:[{type:"text",text:note}],
    }]};
  });
}
