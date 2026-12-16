import { inProject, inspect, integrationPrompt, integrationReminder } from "./bridge.mjs";
import { missed, notice, probe, SearchLoop } from "./search-loop.mjs";

const mutations = new Set(["bash", "edit", "write", "apply_patch"]);

function human(message) {
  return message?.info?.role === "user" && Array.isArray(message.parts) &&
    message.parts.some(p => !p?.synthetic && !p?.ignored && ["text", "file"].includes(p?.type));
}

// Recognize the follow-up by its shape only. Neither the user's text nor
// the answer to a question tool is evidence of an integration decision here.
function reply(messages, id) {
  const assistant = messages[1];
  if (assistant?.info?.role !== "assistant" || assistant.info.sessionID !== id) return false;
  if (messages.length === 3) return human(messages[2]) && messages[2].info.sessionID === id;
  return messages.length === 2 && Array.isArray(assistant.parts) &&
    assistant.parts.some(p => p?.type === "tool" && p.tool === "question" && p.state?.status === "completed");
}

async function server({directory} = {}) {
  const sessions = new Map();
  const starts = new Map();
  function remember(id, request = null) {
    starts.set(id, request);
    if (starts.size > 128) starts.delete(starts.keys().next().value);
  }
  return {
    event: async input => {
      const event = input?.event;
      const props = event?.properties;
      const id = props?.sessionID ?? props?.info?.id;
      if (["session.created", "session.updated"].includes(event?.type) && props?.info?.parentID) {
        remember(id);
      }
      if (event?.type === "session.deleted") starts.delete(id);
      if (["session.idle", "session.deleted", "session.error"].includes(event?.type) ||
          (event?.type === "session.status" && props?.status?.type === "idle")) {
        sessions.delete(id);
        if (starts.get(id)?.pending) remember(id);
      }
    },
    // Title generation shares the session ID. Arm the system hook only for
    // the initial human request and the first reply after a delivered offer.
    "experimental.chat.messages.transform": async (_, output) => {
      const messages = output?.messages;
      if (!Array.isArray(messages) || !human(messages[0])) return;
      const id = messages[0].info.sessionID;
      if (typeof id !== "string" || !id) return;
      const first = messages.length === 1 && !starts.has(id);
      if (!first && !(starts.get(id)?.waiting && reply(messages, id))) return;
      if (!inProject(directory)) return;
      const request = {pending: true, first};
      remember(id, request);
      // Keep only the local reference while awaiting. A child-session event,
      // deletion or cancellation can invalidate this entry in the meantime.
      request.prompt = await (first ? integrationPrompt(directory) : integrationReminder(directory));
    },
    "experimental.chat.system.transform": async (input, output) => {
      const id = input?.sessionID;
      const request = starts.get(id);
      if (!request?.prompt) return;
      remember(id);
      if (!Array.isArray(output?.system) || !inProject(directory)) return;
      if (!output.system.includes(request.prompt)) output.system.push(request.prompt);
      if (request.first) remember(id, {waiting: true});
    },
    "tool.execute.after": async (input, output) => {
      const id = input?.sessionID;
      if (!inProject(directory) || typeof output?.output !== "string") {
        sessions.delete(id);
        return;
      }
      const query = probe(input?.tool, input?.args);
      if (typeof id === "string" && id && missed(query, output.output, output.metadata)) {
        const loop = sessions.get(id) ?? new SearchLoop();
        sessions.set(id, loop);
        // Bound memory even if a client never signals idle or deletion.
        if (sessions.size > 128) sessions.delete(sessions.keys().next().value);
        if (loop.add(query) && !output.output.endsWith(notice)) output.output += "\n\n" + notice;
        return;
      }
      sessions.delete(id);
      if (!mutations.has(input?.tool)) return;
      const text = await inspect(directory, id);
      if (text) output.output += "\n\n" + text;
    },
  };
}

export {server as Baliza};
