import { randomUUID } from "node:crypto";
import { asked, cliFallback, declines, inProject, inspect, integrationPrompt, interpretationGuidance, missingCli,
  offer, plainText, possibleQuestion, refreshMap, submitChoice, toolsEnabled } from "./bridge.mjs";
import { listingProbe, missed, notice, probe, SearchLoop, terminalProbe, terminalNotice, terminalStop, TerminalLoop } from "./search-loop.mjs";

export const inject = ["workingDirectory"];

function message(kind, summary, text) {
  return {
    id: randomUUID(), role: "user",
    source: {kind, form: "notice", summary},
    content: [{type: "text", text}],
  };
}

function appendNotice(decision, kind, summary, text) {
  return {...decision, messages: [...decision.messages, message(kind, summary, text)]};
}

// Harness can resume between turns in a new process. Verify the delivered
// notice and the one visible question in this very session, never model reasoning.
function offered(session, directory) {
  if (session.header?.cwd !== directory || typeof session.eventAt !== "function" ||
      !Number.isSafeInteger(session.seq)) return false;
  let completed = false, question = "";
  try {
    for (let i = session.seq - 1; i >= Math.max(0, session.seq - 64); i--) {
      const {type, data} = session.eventAt(i);
      if (type === "turn/end") {
        if (completed || data.reason?.kind !== "completed") return false;
        completed = true;
      } else if (type === "assistant/message") {
        const model = data.message;
        if (!completed || question || data.turn !== 1 || data.step !== 1 ||
            model?.role !== "assistant" || model.source?.kind !== "model" ||
            !Array.isArray(model.content)) return false;
        const visible = plainText(model.content.filter(p => p.type !== "thinking" && p.type !== "reasoning"));
        question = asked(visible) ? "exact" : possibleQuestion(visible) ? "review" : "";
        if (!question) return false;
      } else if (type === "user/message") {
        if (data.source?.kind === "user") return false;
        if (data.source?.kind === "baliza-integration")
          return plainText(data.content) === offer ? question : false;
      } else if (type === "tool/call" || type === "tool/result") return false;
    }
  } catch { return false; }
  return false;
}

// A resumed conversation can carry an opt-out even in an integrated project.
// Only inspect human messages supplied by this session, once on reload.
function declinedEarlier(session, directory) {
  if (session.header?.cwd !== directory || typeof session.eventAt !== "function" ||
      !Number.isSafeInteger(session.seq)) return false;
  try {
    for (let i = session.seq - 1; i >= 0; i--) {
      const event = session.eventAt(i);
      if (event?.type === "user/message" && event.data?.source?.kind === "user" &&
          declines(event.data.content)) return true;
    }
  } catch { return true; }
  return false;
}

function record(state, data) {
  const message = data?.message;
  const id = message?.toolCallId ?? message?.source?.callId;
  const call = state.calls.get(id);
  const query = call?.query;
  state.calls.delete(id);
  const text = message?.content?.[0]?.text;
  const error = data?.error ?? (message?.isError ? {} : null);
  if (call && !error && !query && !call.terminal) state.changed = true;
  if (!state.cliNotified && missingCli(call?.name, call?.args, text)) state.cli = true;
  const terminal = call?.terminal ?? listingProbe(query, text, data?.meta, error, state.terminal?.listing);
  if (terminal) {
    state.terminal ??= new TerminalLoop();
    const result = state.terminal.add(terminal, text, data?.meta, error);
    state.terminalWarn ||= result.warn;
    state.stop = result.stop && state.notified;
  } else {
    state.terminal = null;
    state.terminalWarn = state.stop = state.notified = false;
  }
  if (!terminal && missed(query, text, data?.meta, error)) {
    state.loop ??= new SearchLoop();
    if (state.loop.add(query)) state.warn = true;
    return;
  }
  // A parallel hit in this step supersedes a pending search warning.
  state.loop = null;
  state.warn = false;
  // Check the initial snapshot and every possible edit. Known read-only
  // navigation between edits does not need a new Python process.
  if ((!query && !terminal?.listing) || !state.checked) state.review = true;
}

export function apply(ctx, config) {
  if (config?.enabled !== true) return;
  const sessions = new WeakMap();
  const started = new WeakSet();
  const muted = new WeakSet();
  ctx.on("session/event", (session, entry) => {
    if (!session || typeof session !== "object") return;
    if (entry?.type === "turn/start" || entry?.type === "turn/end") {
      const previous = sessions.get(session);
      sessions.delete(session);
      if (entry.type === "turn/end" && entry.data?.reason?.kind === "completed" &&
          previous?.changed && !muted.has(session) && !session.header?.parentSessionId &&
          !(session.header?.delegationDepth > 0) && ctx.workingDirectory.get(session) === previous.directory) {
        return refreshMap(previous.directory);
      }
      return;
    }
    if (entry?.type !== "tool/call" && entry?.type !== "tool/result") return;
    const directory = ctx.workingDirectory.get(session);
    if (muted.has(session) || (config.sessionId && config.sessionId !== session.id) || !toolsEnabled(directory)) {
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
    const terminal = terminalProbe(data?.name, data?.arguments);
    if (data.callId) {
      state.calls.set(data.callId, {query, terminal, name:data?.name, args:data?.arguments});
      if (state.calls.size > 128) state.calls.delete(state.calls.keys().next().value);
    }
  });

  ctx.on("agent/pre-step", async (input, next) => {
    const decision = await next();
    const session = input.agent?.session;
    if (!session || typeof session !== "object" || input.signal?.aborted || decision.kind !== "enter") return decision;
    const state = sessions.get(session);
    const first = input.turn === 1 && input.step === 1;
    const follow = input.turn === 2 && input.step === 1;
    if (muted.has(session) || (!state && input.step !== 1)) return decision;
    const directory = ctx.workingDirectory.get(session);
    if (!Array.isArray(decision.messages) || (config.sessionId && config.sessionId !== session.id) ||
        !inProject(directory)) {
      sessions.delete(session);
      return decision;
    }
    const user = decision.messages.find(x => x.source?.kind === "user");
    if (user) {
      sessions.delete(session);
      const fresh = !started.has(session);
      started.add(session);
      const match = follow && decision.messages.filter(x => x.source?.kind === "user").length === 1
        ? offered(session, directory) : false;
      if ((!match && decision.messages.some(x => x.role === "user" && x.source?.kind === "user" && declines(x.content))) ||
          (fresh && !first && toolsEnabled(directory) && declinedEarlier(session, directory))) {
        muted.add(session);
        return decision;
      }
      if (user.role !== "user" ||
          decision.messages.some(x => x.source?.kind === "baliza-integration") ||
          session.header?.delegationDepth > 0 || session.header?.parentSessionId) return decision;
      if (match) {
        const text = match === "exact" ? await submitChoice(directory, plainText(user.content))
          : match === "review" ? interpretationGuidance : "";
        if (!text || input.signal?.aborted || ctx.workingDirectory.get(session) !== directory) return decision;
        return appendNotice(decision, "baliza-choice", "Baliza · project preference", text);
      }
      if (!first || !fresh) return decision;
      const text = await integrationPrompt(directory);
      if (!text || input.signal?.aborted || ctx.workingDirectory.get(session) !== directory ||
          !inProject(directory)) return decision;
      return appendNotice(decision, "baliza-integration", "Baliza · project integration", text);
    }
    if (!state || directory !== state.directory || !toolsEnabled(directory)) {
      sessions.delete(session);
      return decision;
    }
    if (state.stop && !state.calls.size && typeof session.append === "function") {
      sessions.delete(session);
      session.append("user/message", message("baliza-alert", "Baliza · repeated listing, turn paused",
        terminalStop), {surfaceOp:"append"});
      return {kind:"reject"};
    }
    const {review, warn, terminalWarn, cli} = state;
    state.review = state.warn = state.terminalWarn = state.cli = false;
    if (review) state.checked = true;
    const feedback = review ? await inspect(directory, session.id) : "";
    const text = [cli ? cliFallback() : "", feedback, terminalWarn ? terminalNotice : warn ? notice : ""].filter(Boolean).join("\n");
    if (!text || input.signal?.aborted || sessions.get(session) !== state ||
        ctx.workingDirectory.get(session) !== directory || !toolsEnabled(directory)) return decision;
    if (cli && cliFallback()) state.cliNotified = true;
    if (terminalWarn) state.notified = true;
    const summary = terminalWarn ? "Baliza · repeated query" :
      feedback ? "Baliza · architecture review" : "Baliza · searches without results";
    return appendNotice(decision, "baliza-alert", summary, text);
  });
}
