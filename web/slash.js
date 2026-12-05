// Slash commands typed in the message box, Claude Code style.
const MODELS = { nano: "xyro-nano", xyro: "xyro", pro: "xyro-pro", max: "xyro-max", ultra: "xyro-ultra", mini: "xyro" };
const SIMPLE = ["plan", "compact", "clear", "undo", "skills", "agents", "help"];
const EFFORTS = ["low", "medium", "high", "max"];

export const SLASH_HELP = [
  "**Commands**",
  "- `/nano` `/xyro` `/pro` `/max` `/ultra`, or a model's own name such as `/nyx` — switch model (add a message after it to send one)",
  "- `/urgent <message>` — stop what's running now (its answer so far is kept) and do this first, ahead of anything queued",
  "- `/plan` — turn Plan mode on or off",
  "- `/auto <task>` — Xyro sends one brief plan; once you approve it, it does the whole task without asking again",
  "- `/effort low|medium|high|max` — how long it thinks",
  "- `/compact` — shrink this chat into a summary",
  "- `/clear` — start a new chat",
  "- `/project <folder>` — work in a folder (relative paths and XYRO.md/CLAUDE.md come from there); `/project` alone clears it",
  "- `/undo` — undo the file changes from the last reply that made any",
  "- `/skills` — list skills; `/<skill-name> <message>` — use a skill",
  "- `/agents` — list the agent types Xyro can hand side tasks to",
  "- `/design` — open Xyro Design: describe a screen, page or graphic and Xyro designs it on a canvas",
  "- `/help` — this list",
].join("\n");

export function parseSlash(text, skillNames = [], models = []) {
  const t = (text || "").trim();
  if (!t.startsWith("/")) return null;
  const m = t.match(/^\/([\w-]+)\s*([\s\S]*)$/);
  if (!m) return { action: "unknown", arg: t.slice(1), rest: "" };
  const [, name, tail] = m;
  const rest = tail.trim();
  const key = name.toLowerCase();
  if (MODELS[key]) return { action: "model", arg: MODELS[key], rest };
  if (SIMPLE.includes(key)) return { action: key, arg: "", rest };
  if (key === "effort") {
    const level = rest.split(/\s+/)[0].toLowerCase();
    return EFFORTS.includes(level) ? { action: "effort", arg: level, rest: "" } : { action: "unknown", arg: "effort", rest };
  }
  if (key === "project") return { action: "project", arg: rest, rest: "" };
  if (key === "design") return { action: "design", arg: "", rest };
  if (key === "auto") return { action: "auto", arg: "", rest };
  if (key === "urgent") return { action: "urgent", arg: "", rest };
  // a model's own chosen command (Personality), e.g. /nyx
  const own = models.find((m) => (m.command || "").replace(/^\//, "").toLowerCase() === key);
  if (own) return { action: "model", arg: own.id, rest };
  if (skillNames.includes(name)) return { action: "skill", arg: name, rest };
  return { action: "unknown", arg: name, rest };
}
