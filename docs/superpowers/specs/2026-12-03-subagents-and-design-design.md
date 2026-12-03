# Subagents and Xyro Design — design

## Why
The owner wants Xyro to work like Claude: hand work to **subagents**, and have a **design mode like
Claude Design** where you describe a screen, page or graphic and Xyro designs it on a canvas. He asked
for both in one update and left the how to the builder.

## Goals

### Subagents (Claude Code style)
- Agent types defined as Markdown files with frontmatter, in Claude Code's format, so agents move
  between Claude and Xyro: `name`, `description`, `tools` (comma list; empty = all), `model`
  (`nano`, `xyro`, `pro`, `max`, `ultra` or `inherit`), and the body as the agent's instructions.
  Read from `agents/` (Xyro's own) and `%USERPROFILE%\.claude\agents\` (read-only; Xyro's win).
- Built-in agents: `explore` (read-only search and reading, model `inherit`), `general` (all tools),
  `researcher` (web search and fetch, read-only), `designer` (makes design frames, see below).
- One tool, `agent(agent_type, task)`, replaces `delegate`. The subagent gets a fresh context, its
  type's instructions and tools, and returns only its final answer. It shows as a Helper card with the
  agent's name.
- A subagent may run on another model (for example `nano` for quick searching). Only one model fits in
  memory, so the switch costs a model load; the parent's model is loaded again before its next step.
- Subagents can't start subagents, ask the user, plan, or change Xyro itself (as today).
- Xyro can create new agent types with `save_agent`, which asks first (like `save_skill`).
- `/agents` lists the agent types.

### Xyro Design (like Claude Design)
- A **Design** page (sidebar button and `/design`): a list of design projects on the left, a canvas in
  the middle, and an instruction box.
- You describe what you want ("a landing page for my Roblox obby, neon style, 3 versions"). Xyro
  creates **frames**: complete, self-contained HTML/CSS (inline, no external files except images it
  made), each shown live on the canvas at its device size (desktop 1440, tablet 768, phone 390).
- **Iterate:** select a frame and say what to change; Xyro edits that frame. Every change keeps the
  previous version (undo per frame).
- **Assets:** on models that can make images, Xyro may make images for the design (Z-Image) and use
  them in frames.
- **Canvas:** zoom and pan; frames laid out side by side; click to select; rename, duplicate, delete.
- **Export:** download a frame as `.html`, or as `.png` (headless Edge screenshot at the frame's size).
- Projects live in `Xyro Files\Designs\<project>\`: one `.html` per frame version and `design.json`
  (frames, sizes, positions, current versions, the project's notes such as colours and fonts).
- Frames render in sandboxed iframes (`sandbox="allow-scripts"`, no same-origin), so a design's
  JavaScript can never reach the Xyro site or its token.

## Non-goals
- A drag-and-drop visual editor (Xyro edits by instruction; the HTML can be opened and edited anywhere).
- Figma import/export, collaboration, Roblox UI export (later).
- Running subagents in parallel (one model, one slot: they run one after another).

## Anti-goals
- A design frame that can read the site's token, call the site's API or reach Xyro's files.
- A subagent switching models while another chat holds the model (the busy-model rule still applies).

## Approaches considered
- **Design frames as HTML (chosen)** vs generated images of designs: HTML is editable, exact and
  exportable; images can't be iterated precisely. Images are still used as assets.
- **Design as a separate page (chosen)** vs a mode inside the chat page: the canvas needs the whole
  window; a separate page also keeps the two builds out of each other's files.
- **Agent files in Claude's format (chosen)** vs a Xyro-only format: compatibility, as with skills.

## Design
- Subagents: `xyro/agents.py` (load and parse agent files, built-ins in `agents/`), `agent` and
  `save_agent` tools in `xyro/tools/system.py`, `xyro/agent.py` (run a subagent with its type's
  instructions, tools and model; ensure the right model before every step), page: helper card label,
  `/agents`.
- Design: `xyro/design.py` (project store and an APIRouter under `/api/design/...`), tool
  `design_frame(name, html, device)` in `xyro/tools/design.py` (only in design chats; emits
  `design_frame` events), a design chat is a normal chat with `design_project` set and the design skill
  loaded into its instructions; page `web/design.html` + `web/design.js` + `web/design.css`.
- Both parts change `xyro/tools/__init__.py`, `xyro/server.py` and `web/index.html` only by a line or
  two each, so they can be built in parallel and merged.

## Left to the builder
Canvas styling, frame layout, the design skill's wording, built-in agent wording.
