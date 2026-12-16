// Shared by the Harness and OpenCode bundles. Keep fingerprints only, per turn.
import { createHash } from "node:crypto";

export const notice = "Baliza · Buscas repetidas sem resultado. Pare de repetir as consultas e confira a pasta de trabalho. Se faltarem arquivos necessários, informe quais e peça o caminho correto. Não amplie o escopo sem autorização.";

export function probe(tool, args) {
  if (!["glob", "grep", "read"].includes(tool)) return null;
  if (typeof args === "string") {
    try { args = JSON.parse(args); } catch { args = null; }
  }
  const path = args?.filePath ?? args?.file_path ?? args?.path;
  const target = tool === "read" ? path : args?.pattern;
  if (typeof target !== "string" || !target) return {tool};
  const key = [tool, path || ".", target, args?.include, args?.glob];
  return {tool, hash: createHash("sha256").update(JSON.stringify(key)).digest("hex")};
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
