import { inProject, inspect } from "./bridge.mjs";
const mutations = new Set(["bash","edit","write","apply_patch"]);
async function server({directory}={}) {
  return {
    "tool.execute.after": async (input,output) => {
      if (!inProject(directory) || !mutations.has(input?.tool) || typeof output?.output!=="string") return;
      const text=await inspect(directory, input.sessionID);
      if (text) output.output += "\n\n"+text;
    },
  };
}
export {server as Baliza};
