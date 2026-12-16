import { randomUUID } from "node:crypto";
import { inProject, inspect, integrationPrompt } from "./bridge.mjs";
import { missed, notice, probe, SearchLoop } from "./search-loop.mjs";

export const inject = ["workingDirectory"];

function appendNotice(decision, kind, summary, text) {
  return {...decision, messages: [...decision.messages, {
    id: randomUUID(), role: "user",
    source: {kind, form: "notice", summary},
    content: [{type: "text", text}],
  }]};
}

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
  const started = new WeakSet();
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
    if (!session || typeof session !== "object" || input.signal?.aborted || decision.kind !== "enter") return decision;
    const state = sessions.get(session);
    const first = input.turn === 1 && input.step === 1;
    if (!state && !first) return decision;
    const directory = ctx.workingDirectory.get(session);
    if (!Array.isArray(decision.messages) || (config.sessionId && config.sessionId !== session.id) ||
        !inProject(directory)) {
      sessions.delete(session);
      return decision;
    }
    // Only a user's first request can prompt. Never interpret conversation text as consent.
    const user = decision.messages.find(x => x.source?.kind === "user");
    if (user) {
      sessions.delete(session);
      if (!first || user.role !== "user" || started.has(session) ||
          decision.messages.some(x => x.source?.kind === "baliza-integration") ||
          session.header?.delegationDepth > 0 || session.header?.parentSessionId) return decision;
      started.add(session);
      const text = await integrationPrompt(directory);
      if (!text || input.signal?.aborted || ctx.workingDirectory.get(session) !== directory ||
          !inProject(directory)) return decision;
      return appendNotice(decision, "baliza-integration", "Baliza · integração do projeto", text);
    }
    if (!state || directory !== state.directory) {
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
    const summary = feedback ? "Baliza · revisão da arquitetura" : "Baliza · buscas sem resultado";
    return appendNotice(decision, "baliza-alert", summary, text);
  });
}
