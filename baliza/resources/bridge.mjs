import { spawn } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { resolve, relative, isAbsolute, sep } from "node:path";
import { fileURLToPath } from "node:url";
const state = JSON.parse(readFileSync(new URL("./project.json", import.meta.url), "utf8"));
const script = fileURLToPath(new URL("./runtime/baliza/hook_runtime.py", import.meta.url));
const root = realpathSync(state.root);

export function inProject(location) {
  if (typeof location !== "string" || !isAbsolute(location)) return false;
  try {
    const rel = relative(root, realpathSync(location));
    return !isAbsolute(rel) && rel !== ".." && !rel.startsWith(".."+sep);
  } catch { return false; }
}
export function inspect(location, sessionId) {
  if (!inProject(location)) return Promise.resolve("");
  const event = JSON.stringify({ cwd: resolve(location), hook_event_name: "PostToolUse",
    session_id: typeof sessionId === "string" ? sessionId : undefined });
  return new Promise((done) => {
    const child = spawn(state.python, ["-B","-I","-S",script,"--root",root,"--base",state.baseline,"--event","PostToolUse",...(state.portable ? ["--portable"] : [])],
      { shell: false, windowsHide: true, stdio:["pipe","pipe","ignore"] });
    let body="";
    let failed=false;
    const fallback = "Baliza não conseguiu verificar a arquitetura. Rode check antes de concluir.";
    child.stdin.on("error",() => {});
    const timer=setTimeout(() => { failed=true; child.kill(); done(fallback); }, state.timeoutMs);
    child.on("error",() => { failed=true; clearTimeout(timer); done(fallback); });
    child.stdout.setEncoding("utf8").on("data",data => {
      if (body.length+data.length>32768) { failed=true; child.kill(); }
      else body+=data;
    });
    child.on("close",code => {
      clearTimeout(timer);
      if (failed || code!==0) return done(fallback);
      try { done(JSON.parse(body).hookSpecificOutput?.additionalContext ?? ""); }
      catch { done(fallback); }
    });
    child.stdin.end(event);
  });
}
