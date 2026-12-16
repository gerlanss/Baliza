import { inProject, inspect } from "./bridge.mjs";
import { missed, notice, probe, SearchLoop } from "./search-loop.mjs";

const mutations = new Set(["bash", "edit", "write", "apply_patch"]);

async function server({directory} = {}) {
  const sessions = new Map();
  return {
    event: async ({event}) => {
      const props = event?.properties;
      if (["session.idle", "session.deleted", "session.error"].includes(event?.type) ||
          (event?.type === "session.status" && props?.status?.type === "idle")) {
        sessions.delete(props?.sessionID ?? props?.info?.id);
      }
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
        if (loop.add(query)) output.output += "\n\n" + notice;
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
