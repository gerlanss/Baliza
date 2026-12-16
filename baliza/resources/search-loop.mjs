// Shared by the Harness and OpenCode bundles. Keep fingerprints only, per turn.
import { createHash } from "node:crypto";

export const notice = "Baliza · Searches keep returning no results. Stop repeating the queries and check the working folder. If required files are missing, say which ones and ask for the correct path. Do not expand the scope without authorization.";

export function probe(tool, args) {
  if (!["glob", "grep", "read"].includes(tool)) return null;
  if (typeof args === "string") {
    try { args = JSON.parse(args); } catch { args = null; }
  }
  const path = args?.filePath ?? args?.file_path ?? args?.path;
  const target = tool === "read" ? path : args?.pattern;
  if (typeof target !== "string" || !target) return {tool};
  const key = [tool, path || ".", target, args?.include, args?.glob];
  const internal = tool === "glob" && /(?:\.baliza|baliza\.md|integracao\.txt|last\.json|\.gitignore)/i.test(target+" "+(path || ""));
  return {tool, internal, hash: createHash("sha256").update(JSON.stringify(key)).digest("hex")};
}

// An offer can leave its own files in a new workspace. Never suppress an
// explicit lookup for them, nor assume that a file's contents are a path list.
function onlyMetadata(query, text, meta, error) {
  if (query?.tool !== "glob" || query.internal || error || meta?.truncated) return false;
  const paths = Array.isArray(meta?.paths) ? meta.paths :
    typeof text === "string" && text.length <= 2048 ? text.trim().split(/\r?\n/) : [];
  return paths.length > 0 && paths.length <= 5 && paths.some(p => typeof p === "string" && p.includes(".baliza")) &&
    paths.every(p => typeof p === "string" &&
    /^(?:\.\/)?(?:\.baliza\/(?:preferences\/(?:\.gitignore|integracao\.txt)|integration\/(?:\.gitignore|last\.json))|docs\/BALIZA\.md)$/.test(p.replaceAll("\\","/")));
}

// A glob can be stuck even if it keeps finding real files. Distinguish an
// actual hit from the empty results handled by SearchLoop.
export function listingProbe(query, text, meta, error, tracking = false) {
  if (query?.tool !== "glob" || !query.hash || meta?.truncated || error || typeof text !== "string") return null;
  if (onlyMetadata(query, text, meta, error)) return {hash:"baliza-metadata", listing:true};
  // A miss between successful listings is still part of the same scan.
  // Standalone empty searches keep the shared glob/grep diagnostic.
  if (!tracking && (!text.trim() || missed(query,text,meta,error))) return null;
  return {hash:query.hash, listing:true};
}

// Match tool summaries only. A source file containing "No files found" is a hit.
export function missed(query, text, meta, error) {
  if (!query || meta?.truncated) return false;
  if (query.tool === "read") {
    if (error) return ["FS_NOT_FOUND", "FS_NOT_REGULAR_FILE"].includes(error.code);
    return typeof text === "string" && text.length < 4096 &&
      /^<path>[^\r\n]*<\/path>\s*<type>directory<\/type>\s*<entries>\s*\(0 entries\)\s*<\/entries>\s*$/u.test(text);
  }
  if (error) return false;
  if (onlyMetadata(query, text, meta, error)) return true;
  const count = meta?.total ?? (query.tool === "glob" ? meta?.count : meta?.matches);
  if (count !== undefined) return count === 0;
  return typeof text === "string" && /^(?:No files found|No matches found)\.?\s*$/i.test(text);
}

export class SearchLoop {
  #seen = new Set();
  #attempts = 0;
  #repeats = 0;
  #warned = false;

  // Call only on confirmed misses. Discard the instance on progress or turn end.
  add(query) {
    if (this.#warned) return false;
    this.#attempts++;
    if (query.hash) {
      if (this.#seen.has(query.hash)) this.#repeats++;
      this.#seen.add(query.hash);
    }
    // A A A, A B A B, or six misses even when the agent keeps rephrasing.
    this.#warned = this.#repeats >= 2 || this.#attempts >= 6;
    return this.#warned;
  }
}

export const terminalNotice = "Baliza · Queries are repeating without a change. Stop listing files. Respond to the original request using what you have already read. If code is missing, ask for the correct path.";
export const terminalStop = "Baliza · The listing continued to repeat without a change after the warning. The turn was stopped to avoid further calls.";

const terminals = new Set([
  "pwsh", "powershell", "bash", "cmd", "shell", "terminal", "sh", "zsh",
  "exec_command", "run_command", "run_in_terminal", "execute_command", "shell_command",
]);
const listings = /^(?:ls|dir|gci|get-childitem|tree)(?:\s|$)/i;
const queries = /^(?:pwd|get-location|get-item|test-path|resolve-path|get-content|cat|type|rg|grep|findstr|select-string|find|fd)(?:\s|$)/i;

// Deliberately recognize a small read-only subset. Never escalate a general
// script, a build, a poll, or a listing followed by an unknown action.
function fileQuery(command) {
  const plain = command.replace(/^(?:cmd(?:\.exe)?\s+\/c|(?:pwsh|powershell|bash|sh|zsh)(?:\.exe)?\s+-(?:c|command))\s+/i, "")
    .replace(/^(["'])(.*)\1$/u, "$2")
    .replace(/^(?:get-location|pwd)\s*(?:\|\s*out-string\s*)?;\s*(?=(?:get-childitem|gci|ls|dir)\b)/i, "");
  const [head, ...steps] = plain.split(/[;\n|]/).map(part => part.trim());
  const [, variable, call] = /^(?:(\$\w+)\s*=\s*)?(.*)$/u.exec(head) ?? [];
  if (!call || /[&<>\x60()]|\s(?:--?exec\S*|--?delete|--?fprint\S*|--?pre|-X|-x|\/f:)(?:\s|=|$)/i.test(call)) return null;
  const listing = listings.test(call);
  if (!listing && !queries.test(call)) return null;
  for (const step of steps) {
    if (!step || /^(?:select-object|format-table|out-string|measure-object)(?:\s+[-.\w ,]+)?$/i.test(step)) continue;
    if (/^(?:foreach-object|%)\s*\{\s*\$_\.\w+\s*\}$/i.test(step)) continue;
    if (variable) {
      const value = step.toLowerCase().replace(/^"[^"$]*\$[(](\$\w+\.count)[)]"$/u, "$1");
      if (value === variable.toLowerCase() || value === variable.toLowerCase() + ".count") continue;
    }
    return null;
  }
  return {listing};
}

const fingerprint = fields => createHash("sha256").update(JSON.stringify(fields)).digest("hex");
const folder = path => typeof path === "string" && /^[a-z]:[\\/][^\\/]/i.test(path)
  ? path.replace(/[\\/]+$/, "") : path;

export function terminalProbe(tool, args) {
  const name = typeof tool === "string" && tool.toLowerCase().replace(/\.exe$/, "");
  if (!terminals.has(name)) return null;
  if (typeof args === "string") {
    try { args = JSON.parse(args); } catch { return null; }
  }
  const command = args?.command ?? args?.cmd ?? args?.script;
  if (typeof command !== "string") return null;
  const query = fileQuery(command.trim());
  if (!query) return null;
  const cwd = args.cwd ?? args.workdir ?? args.workingDirectory ?? args.working_directory;
  return {...query, hash:fingerprint([name, command, folder(cwd)])};
}

export class TerminalLoop {
  #recent = [];
  #same = 0;
  #stale = 0;
  #afterWarning = 0;
  #warned = false;

  get listing() { return this.#recent[0]?.listing === true; }

  add(query, text, meta, error) {
    if (!query?.hash || meta?.truncated || meta?.running || (typeof text !== "string" && !error)) {
      this.#recent = [];
      this.#same = this.#stale = this.#afterWarning = 0;
      this.#warned = false;
      return {warn:false, stop:false};
    }
    const hash = query.hash;
    const key = fingerprint([hash, text, folder(meta?.cwd), meta?.exit ?? meta?.exitCode,
      Boolean(error), error?.code, error?.message]);
    // Alternating outputs from the same command are progress, not A B A B.
    if (this.#recent.some(item => item.hash === hash && item.key !== key)) this.#recent = [];
    const [a, b, c] = this.#recent;
    const repeated = this.#recent.some(item => item.key === key);
    if (!repeated) this.#warned = false;
    this.#stale = repeated && query.listing && a.listing ? this.#stale + 1 : 0;
    this.#afterWarning = this.#warned && this.#stale ? this.#afterWarning + 1 : 0;
    this.#same = key === a?.key ? this.#same + 1 : 1;
    const alternating = key !== a?.key && key === b?.key && a.key === c?.key;
    const warn = !this.#warned && (this.#same >= 3 || alternating || this.#stale >= 3);
    this.#warned ||= warn;
    this.#recent = [{hash, key, listing:query.listing}, ...this.#recent.slice(0, 11)];
    return {warn, stop:this.#afterWarning === 2};
  }
}
