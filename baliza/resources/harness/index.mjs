import { randomUUID } from "node:crypto";
import { inProject, inspect } from "./bridge.mjs";
import { missed, notice, probe, SearchLoop } from "./search-loop.mjs";

export const inject = ["workingDirectory"];

function record(state, data) {
  const message = data?.message;
  const id = message?.toolCallId ?? message?.source?.callId;
  const query = state.calls.get(id);
  state.calls.delete(id);
  const text = message?.content?.[0]?.text;
  const error = data?.error ?? (message?.isError ? {} : null);
  if (missed(query, text, data?.meta, error)) {
    state.loop ??= new SearchLoop();
    if (state.loop.add(query)) state.warn = true;
    return;
  }
  // A parallel hit in this step supersedes a pending search warning.
  state.loop = null;
  state.warn = false;
  // Check the initial snapshot and every possible edit. Known read-only
  // navigation between edits does not need a new Python process.
  if (!query || !state.checked) state.review = true;
}

export function apply(ctx, config) {
  if (config?.enabled !== true) return;
  const sessions = new WeakMap();
  ctx.on("session/event", (session, entry) => {
    if (!session || typeof session !== "object") return;
    if (entry?.type === "turn/start" || entry?.type === "turn/end") {
      sessions.delete(session);
      return;
    }
    if (entry?.type !== "tool/call" && entry?.type !== "tool/result") return;
    const directory = ctx.workingDirectory.get(session);
    if (!inProject(directory) || (config.sessionId && config.sessionId !== session.id)) {
      sessions.delete(session);
      return;
    }
    let state = sessions.get(session);
    if (state?.directory !== directory) {
      state = {directory, calls: new Map()};
      sessions.set(session, state);
    }
    const data = entry.data;
    if (entry.type === "tool/result") return record(state, data);
    const query = probe(data?.name, data?.arguments);
    if (query && data.callId) {
      state.calls.set(data.callId, query);
      if (state.calls.size > 128) state.calls.delete(state.calls.keys().next().value);
    }
  });

  ctx.on("agent/pre-step", async (input, next) => {
    const decision = await next();
    const session = input.agent?.session;
    const state = sessions.get(session);
    if (!state || input.signal?.aborted || decision.kind !== "enter") return decision;
    const directory = ctx.workingDirectory.get(session);
    if (directory !== state.directory || !inProject(directory) || !Array.isArray(decision.messages) ||
        decision.messages.some(x => x.source?.kind === "user")) {
      sessions.delete(session);
      return decision;
    }
    const {review, warn} = state;
    state.review = state.warn = false;
    if (review) state.checked = true;
    const feedback = review ? await inspect(directory, session.id) : "";
    const text = feedback || (warn ? notice : "");
    if (!text || input.signal?.aborted || sessions.get(session) !== state ||
        ctx.workingDirectory.get(session) !== directory) return decision;
    return {...decision, messages: [...decision.messages, {
      id: randomUUID(), role: "user",
      source: {kind: "baliza-alert", form: "notice",
               summary: feedback ? "Baliza · revisão da arquitetura" : "Baliza · buscas sem resultado"},
      content: [{type: "text", text}],
    }]};
  });
}
