import { asked, cliFallback, declines, inProject, inspect, integrationPrompt, interpretationGuidance, missingCli,
  offer, plainText, possibleQuestion, refreshMap, submitChoice, toolsEnabled } from "./bridge.mjs";
import { listingProbe, missed, notice, probe, SearchLoop, terminalProbe, terminalNotice, TerminalLoop } from "./search-loop.mjs";

const mutations = new Set(["bash", "edit", "write", "apply_patch"]);

function human(message) {
  return message?.info?.role === "user" && Array.isArray(message.parts) &&
    message.parts.some(p => !p?.synthetic && !p?.ignored && ["text", "file"].includes(p?.type));
}

function reply(messages, id) {
  const assistant = messages[1];
  if (assistant?.info?.role !== "assistant" || assistant.info.sessionID !== id ||
      assistant.info.error || !Array.isArray(assistant.parts)) return "";
  const visible = assistant.parts.filter(p => !["reasoning","step-start","step-finish"].includes(p?.type));
  if (messages.length === 3 && human(messages[2]) && messages[2].info.sessionID === id) {
    const question = plainText(visible), answer = plainText(messages[2].parts);
    if (answer && asked(question)) return {answer, exact:true};
    if (answer && possibleQuestion(question)) return {answer, exact:false};
  }
  // Only structured answers from the native question tool. Never parse its output text.
  const [part] = visible;
  const state = part?.state;
  const questions = state?.input?.questions;
  const answers = state?.metadata?.answers;
  if (messages.length !== 2 || visible.length !== 1 || part?.type !== "tool" || part.tool !== "question" ||
      state?.status !== "completed" || !Array.isArray(questions) || questions.length !== 1 ||
      !Array.isArray(answers) || answers.length !== 1 ||
      !Array.isArray(answers[0]) || answers[0].length !== 1 || typeof answers[0][0] !== "string") return "";
  const answer = answers[0][0].trim(), question = questions[0]?.question;
  if (answer && asked(question)) return {answer, exact:true};
  if (answer && possibleQuestion(question)) return {answer, exact:false};
  return "";
}

async function server({directory} = {}) {
  const sessions = new Map();
  const starts = new Map();
  const cliNotified = new Set();
  const changed = new Set();
  function remember(id, request = null) {
    starts.set(id, request);
    if (starts.size > 128) starts.delete(starts.keys().next().value);
  }
  function active(id) {
    if (!starts.get(id)?.muted && toolsEnabled(directory)) return true;
    sessions.delete(id);
    cliNotified.delete(id);
    return false;
  }
  return {
    event: async input => {
      const event = input?.event;
      const props = event?.properties;
      const id = props?.sessionID ?? props?.info?.id;
      if (["session.created", "session.updated"].includes(event?.type) && props?.info?.parentID) {
        remember(id, {child:true});
      }
      if (event?.type === "session.deleted") starts.delete(id);
      if (["session.idle", "session.deleted", "session.error"].includes(event?.type) ||
          (event?.type === "session.status" && props?.status?.type === "idle")) {
        sessions.delete(id);
        cliNotified.delete(id);
        if (starts.get(id)?.pending) remember(id);
        if (changed.delete(id) && (event.type === "session.idle" || event.type === "session.status") &&
            !starts.get(id)?.child && active(id)) await refreshMap(directory);
      }
    },
    // Title generation shares the session ID. Arm the system hook only for
    // the initial human request and the first reply after a delivered offer.
    "experimental.chat.messages.transform": async (_, output) => {
      const messages = output?.messages;
      if (!Array.isArray(messages) || !human(messages[0])) return;
      const id = messages[0].info.sessionID;
      if (typeof id !== "string" || !id) return;
      const fresh = !starts.has(id);
      const previous = starts.get(id);
      const answer = !fresh && previous?.waiting && previous.initial === messages[0].info.id
        ? reply(messages, id) : "";
      const optedOut = m => human(m) && m.info.sessionID === id && declines(m.parts);
      if (fresh ? messages.some(optedOut) : !answer && optedOut(messages.at(-1))) {
        remember(id, {muted:true});
        sessions.delete(id);
        cliNotified.delete(id);
        return;
      }
      const first = messages.length === 1 && fresh;
      if (fresh && !first) return remember(id);
      if (!first && (!previous?.waiting || messages.length < 2)) return;
      if (!inProject(directory)) return;
      const initial = messages[0].info.id;
      if (!first && !answer) return remember(id);
      const request = {pending: true, first, initial};
      remember(id, request);
      // Keep only the local reference while awaiting. A child-session event,
      // deletion or cancellation can invalidate this entry in the meantime.
      request.prompt = first ? await integrationPrompt(directory)
        : answer.exact ? await submitChoice(directory, answer.answer) : interpretationGuidance;
    },
    "experimental.chat.system.transform": async (input, output) => {
      const id = input?.sessionID;
      const request = starts.get(id);
      if (!request?.prompt) return;
      remember(id);
      if (!Array.isArray(output?.system) || !inProject(directory)) return;
      if (!output.system.includes(request.prompt)) output.system.push(request.prompt);
      if (request.first && request.prompt === offer) remember(id, {waiting:true, initial:request.initial});
    },
    "tool.execute.before": async (input, output) => {
      const blocked = sessions.get(input?.sessionID)?.blocked;
      if (!blocked || !active(input.sessionID)) return;
      const action = terminalProbe(input.tool, output?.args) ?? probe(input.tool, output?.args);
      if (action?.hash && blocked.has(action.hash)) {
        throw new Error("Baliza · Repeated listing. Use the previous result or ask the user for the path.");
      }
    },
    "tool.execute.after": async (input, output) => {
      const id = input?.sessionID;
      if (!active(id) || typeof output?.output !== "string") {
        sessions.delete(id);
        return;
      }
      if (typeof id === "string" && id && !cliNotified.has(id) &&
          missingCli(input?.tool, input?.args, output.output)) {
        const text = cliFallback();
        if (text && !output.output.includes(text)) {
          output.output += "\n\n" + text;
          cliNotified.add(id);
          if (cliNotified.size > 128) cliNotified.delete(cliNotified.values().next().value);
        }
      }
      const query = probe(input?.tool, input?.args);
      const terminal = terminalProbe(input?.tool, input?.args) ??
        listingProbe(query, output.output, output.metadata, null, sessions.get(id)?.terminal?.listing);
      if (typeof id === "string" && id && (terminal || missed(query, output.output, output.metadata))) {
        const state = sessions.get(id) ?? {};
        sessions.set(id, state);
        // Bound memory even if a client never signals idle or deletion.
        if (sessions.size > 128) sessions.delete(sessions.keys().next().value);
        if (!terminal) {
          state.terminal = state.blocked = state.last = null;
          state.search ??= new SearchLoop();
          if (state.search.add(query) && !output.output.endsWith(notice)) output.output += "\n\n" + notice;
          return;
        }
        state.search = null;
        state.terminal ??= new TerminalLoop();
        const {warn, stop} = state.terminal.add(terminal, output.output, output.metadata);
        const current = query?.hash ?? terminal.hash;
        state.blocked = stop ? new Set([current,state.last]) : null;
        state.last = current;
        if (warn) output.output += "\n\n" + terminalNotice;
        if (terminal.listing) return;
      } else {
        sessions.delete(id);
      }
      if (!mutations.has(input?.tool)) return;
      if (!terminal && typeof id === "string" && id && !starts.get(id)?.child) {
        changed.add(id);
        if (changed.size > 128) changed.delete(changed.values().next().value);
      }
      const text = await inspect(directory, id);
      if (text && active(id)) output.output += "\n\n" + text;
    },
  };
}

export {server as Baliza};
