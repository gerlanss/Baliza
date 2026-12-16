import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, lstatSync, readFileSync, realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve, relative, isAbsolute, sep } from "node:path";
import { fileURLToPath } from "node:url";
const state = JSON.parse(readFileSync(new URL("./project.json", import.meta.url), "utf8"));
const global = state.mode === "user";
const script = fileURLToPath(new URL(global ? "../global_hook.py" : "./runtime/baliza/hook_runtime.py", import.meta.url));
const root = global ? null : realpathSync(state.root);
// The managed CLI is relative to the installed plugin, never to the project.
const launcher = global && process.platform === "win32"
  ? fileURLToPath(new URL("../../../bin/baliza.cmd", import.meta.url)) : "";

export function cliFallback() {
  try {
    if (!launcher || !statSync(launcher).isFile()) return "";
  } catch { return ""; }
  const path = launcher.replaceAll("'", "''");
  return "Baliza · If baliza is not on PATH, use & '" + path +
    "' in PowerShell with the same arguments. Do not search for the executable.";
}

export function missingCli(tool, args, text) {
  if (!["pwsh","powershell","bash","shell","terminal","exec_command"].includes(
      typeof tool === "string" ? tool.toLowerCase().replace(/\.exe$/, "") : "")) return false;
  if (typeof args === "string") {
    try { args = JSON.parse(args); } catch { return false; }
  }
  const command = args?.command ?? args?.cmd ?? args?.script;
  if (typeof command !== "string" || !/^\s*baliza(?:\.cmd)?(?:\s|$)/i.test(command)) return false;
  return typeof text === "string" && text.length < 32768 &&
    /(?:CommandNotFoundException|(?:baliza(?:\.cmd)?\s*:\s*)?(?:o termo|the term)\s+['"]?baliza(?:\.cmd)?['"]?\s+(?:não é reconhecido|is not recognized)|(?:^|\n)(?:[^:\r\n]+:\s*)?baliza(?:\.cmd)?:\s*(?:command not found|not found))/im.test(text);
}

export function inProject(location) {
  if (typeof location !== "string" || !isAbsolute(location)) return false;
  try {
    if (global) return statSync(location).isDirectory();
    const rel = relative(root, realpathSync(location));
    return !isAbsolute(rel) && rel !== ".." && !rel.startsWith(".."+sep);
  } catch { return false; }
}

// Only a human message can silence this conversation. Never turn a task,
// tool output or a mention of Baliza into a saved project preference.
const optOut = [
  /\bsem(?: (?:usar|chamar|integrar|ativar))?(?: [ao])? baliza\b/iu,
  /\bn[aã]o quero(?: [ao])? baliza\b/iu,
  /\bn[aã]o (?:quero (?:que )?)?(?:(?:tu|voc[eê]) )?(?:us|cham|integr|ativ|utiliz)(?:e|ar|a)(?: [ao])? baliza\b/iu,
  /\b(?:without(?: using)?|(?:don['’]t|do not) (?:use|call|enable|integrate)) baliza\b/iu,
];
export function declines(parts) {
  return Array.isArray(parts) && parts.some(p => {
    if (p?.type !== "text" || p.synthetic || p.ignored || typeof p.text !== "string") return false;
    const text = p.text.normalize("NFC").replace(/\s+/gu," ");
    return optOut.some(pattern => pattern.test(text));
  });
}

// Match preference._profile_file. Only the presence of a refusal matters
// here. Profile contents can never grant permission to run tools.
function hasRefusal(directory) {
  const windows = process.platform === "win32";
  const base = windows ? process.env.LOCALAPPDATA || join(homedir(),"AppData","Local")
    : process.env.XDG_STATE_HOME || join(homedir(),".local","state");
  if (!isAbsolute(base)) return false;
  const path = realpathSync.native(directory);
  const key = createHash("sha256").update(windows ? path.toLowerCase() : path).digest("hex");
  return !!lstatSync(join(base,"Baliza","preferences",key+".txt"),{throwIfNoEntry:false});
}

// Only an absent preference returns null. Invalid or unreadable choices
// cannot enable tools, even when an old integration receipt still exists.
function preferenceAllows(location) {
  try {
    const {file, limit, yes} = state.preference;
    const parts = file.split("/");
    let path = root ?? location;
    if (hasRefusal(path)) return false;
    for (const dir of parts.slice(0,-1)) {
      path = join(path, dir);
      const info = lstatSync(path, {throwIfNoEntry:false});
      if (!info) return null;
      if (!info.isDirectory()) return false;
    }
    path = join(path, parts.at(-1));
    const info = lstatSync(path, {throwIfNoEntry:false});
    if (!info) return null;
    if (!info.isFile() || info.nlink !== 1 || info.size > limit) return false;
    const raw = readFileSync(path, "utf8").replace(/^\uFEFF/u,"");
    if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\uFEFF]/u.test(raw)) return false;
    const key = raw.normalize("NFC").trim().toLowerCase().replace(/\s+/gu," ").replace(/[.!]+$/u,"").trim();
    return yes.includes(key);
  } catch { return false; }
}

// Explicit project bundles predate onboarding and can operate without a file.
// Global adapters require a positive choice. Recheck on manual changes.
export function toolsEnabled(location) {
  return inProject(location) && (preferenceAllows(location) ?? !global);
}

export const question = "Quer integrar a Baliza neste projeto? A IA poderá documentar e reorganizar código e rodar verificações locais.";
export const englishQuestion = "Would you like to integrate Baliza into this project? The AI may document and reorganize code and run local checks.";
export const offer = "Ask in the user's language. If a clear, unconditional reply was not saved, " +
  "internally record canonical Yes, No or Later with baliza preference --answer TEXT --apply. " +
  "Respect conditions; never infer approval. Never ask the user to run commands.\n" +
  "EN: " + englishQuestion + "\nPT: " + question;

export const interpretationGuidance = "Baliza · Check the previous assistant message and user reply. " +
  "Only if it was a standalone, affirmative offer to integrate Baliza and the reply is unambiguous and unconditional, " +
  "record Yes, No, or Later with baliza preference --answer TEXT --apply. The agent runs this internally. " +
  "If conditional or unclear, do not record approval or integrate; respect the user's conditions.";

// Other-language questions receive guidance only. They never trigger a saved choice.
export function possibleQuestion(text) {
  if (typeof text !== "string" || text.length > 512 || !/\bbaliza\b/iu.test(text)) return false;
  const marks = text.match(/[?？؟]/gu);
  return marks?.length === 1 && /[?？؟]\s*$/u.test(text) &&
    /\b(?:integr[\p{L}]*|add|connect|activ[\p{L}]*|ativ[\p{L}]*|habilit[\p{L}]*|enable|instal[\p{L}]*|agreg[\p{L}]*|ajout[\p{L}]*)\b/iu.test(text);
}

export async function integrationPrompt(location) {
  if (!inProject(location) || preferenceAllows(location) !== null) return "";
  const event = {cwd:resolve(location), hook_event_name:"SessionStart", source:"startup"};
  const prompt = await run(event, ["--preference-context","offer"], "", 4000);
  return prompt.includes(englishQuestion) ? offer : prompt;
}

export function plainText(parts) {
  if (!Array.isArray(parts) || parts.length !== 1) return "";
  const [part] = parts;
  return part?.type === "text" && !part.synthetic && !part.ignored && typeof part.text === "string"
    ? part.text.trim() : "";
}

export function asked(text) {
  if (typeof text !== "string") return false;
  const bare = text.replace(/[*_“”"]/gu, "").replace(/\s+/gu, " ").trim();
  const selected = [question, englishQuestion].find(q =>
    bare === q || bare === q.split("?")[0] + "?" || bare.startsWith(q + " "));
  if (!selected) return false;
  if (bare === selected || bare === selected.split("?")[0] + "?") return true;
  // Some clients append a list of options. Never accept another question,
  // instructions, a negation or arbitrary text after the original offer.
  const suffix = bare.slice(selected.length + 1);
  if (selected === question)
    return /^(?:responda |opções: )?sim, não(?:,| ou) depois(?: ou (?:escreva livremente|texto livre))?(?: [—-] a escolha será registrada pelo plugin)?\.?$/iu.test(suffix);
  return /^(?:answer |options: )?yes, no(?:,| or) later(?: or (?:write freely|free text))?(?: [—-] the plugin will save your choice)?\.?$/iu.test(suffix);
}

export async function submitChoice(location, answer) {
  if (!inProject(location) || !answer || answer.length > 512 || /[\r\n]/.test(answer)) return Promise.resolve("");
  const target = root ?? realpathSync(location);
  const program = fileURLToPath(new URL(global ? "../onboarding.py" : "./runtime/baliza/onboarding.py", import.meta.url));
  const response = await execute(program, [target], answer,
    "Baliza · Could not confirm the preference. Report the pending step without repeating commands.", state.timeoutMs);
  if (/^Baliza · (?:Mapa criado|Integração concluída|Map created|Integration completed)\./.test(response)) {
    const fallback = cliFallback();
    return [response, fallback].filter(Boolean).join("\n");
  }
  return response;
}

export function inspect(location, sessionId) {
  if (!toolsEnabled(location)) return Promise.resolve("");
  if (global && !existsSync(join(location, ".baliza/integration/last.json"))) return Promise.resolve("");
  const event = {cwd: resolve(location), hook_event_name: "PostToolUse",
    session_id: typeof sessionId === "string" ? sessionId : undefined};
  return run(event, [], "Baliza could not verify the architecture. Run check before finishing.", state.timeoutMs);
}

// Completion is maintenance only. Never inject a second message or ask the
// host for another model step. Re-check consent after the last tool call.
export async function refreshMap(location) {
  if (!inProject(location) || preferenceAllows(location) !== true ||
      !existsSync(join(root ?? location, ".baliza/integration/last.json"))) return;
  await run({cwd:resolve(location), hook_event_name:"Stop"}, ["--map-only"], "", state.timeoutMs);
}

function run(event, options, fallback, timeout) {
  const args = global ? ["native"] : ["--root",root,"--base",state.baseline,
    "--event",event.hook_event_name,...options,...(state.portable ? ["--portable"] : [])];
  return execute(script, args, event, fallback, timeout);
}

function execute(program, args, event, fallback, timeout) {
  return new Promise((done) => {
    const child = spawn(state.python, ["-B","-I","-S",program,...args],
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
