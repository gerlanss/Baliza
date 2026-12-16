import { spawn } from "node:child_process";
import { existsSync, readFileSync, realpathSync, statSync } from "node:fs";
import { join, resolve, relative, isAbsolute, sep } from "node:path";
import { fileURLToPath } from "node:url";
const state = JSON.parse(readFileSync(new URL("./project.json", import.meta.url), "utf8"));
const global = state.mode === "user";
const script = fileURLToPath(new URL(global ? "../global_hook.py" : "./runtime/baliza/hook_runtime.py", import.meta.url));
const root = global ? null : realpathSync(state.root);

export function inProject(location) {
  if (typeof location !== "string" || !isAbsolute(location)) return false;
  try {
    if (global) return statSync(location).isDirectory();
    const rel = relative(root, realpathSync(location));
    return !isAbsolute(rel) && rel !== ".." && !rel.startsWith(".."+sep);
  } catch { return false; }
}
export function integrationPrompt(location) {
  return preferenceContext(location, "offer", "Confira baliza preference antes de integrar.");
}

export function integrationReminder(location) {
  return preferenceContext(location, "reminder", "");
}

function preferenceContext(location, kind, fallback) {
  if (!inProject(location)) return Promise.resolve("");
  const event = {cwd: resolve(location), hook_event_name: "SessionStart", source: "startup", reminder: kind === "reminder"};
  return run(event, ["--preference-context", kind], fallback, 4000);
}

export function inspect(location, sessionId) {
  if (!inProject(location)) return Promise.resolve("");
  if (global && !existsSync(join(location, ".baliza/integration/last.json"))) return Promise.resolve("");
  const event = {cwd: resolve(location), hook_event_name: "PostToolUse",
    session_id: typeof sessionId === "string" ? sessionId : undefined};
  return run(event, [], "Baliza não conseguiu verificar a arquitetura. Rode check antes de concluir.", state.timeoutMs);
}

function run(event, options, fallback, timeout) {
  return new Promise((done) => {
    const args = global ? ["native"] : ["--root",root,"--base",state.baseline,
      "--event",event.hook_event_name,...options,...(state.portable ? ["--portable"] : [])];
    const child = spawn(state.python, ["-B","-I","-S",script,...args],
      { shell: false, windowsHide: true, stdio:["pipe","pipe","ignore"] });
    let body="";
    let failed=false;
    child.stdin.on("error",() => {});
    const timer=setTimeout(() => { failed=true; child.kill(); done(fallback); }, timeout);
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
    child.stdin.end(JSON.stringify(event));
  });
}
