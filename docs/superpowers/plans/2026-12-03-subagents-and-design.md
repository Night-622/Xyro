# Subagents and Xyro Design — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude-Code-style subagents for Xyro, and a Claude-Design-style Design page, in one update.

**Architecture:** Two independent parts built in parallel (separate git worktrees), then merged. Part A touches `xyro/agents.py` (new), `agents/` (new), `xyro/agent.py`, `xyro/tools/system.py`, `web/slash.js`, `web/app.js` (helper card label, `/agents`). Part B touches `xyro/design.py` (new), `xyro/tools/design.py` (new), `skills/design/SKILL.md` (new), `web/design.html|js|css` (new). Shared files get at most a few lines each: `xyro/tools/__init__.py`, `xyro/server.py`, `web/index.html`.

**Tech Stack:** Python 3.14 (FastAPI, pytest), vanilla JS ES modules (`node --test`), headless Edge.

**Spec:** `docs/superpowers/specs/2026-12-03-subagents-and-design-design.md`

## Global Constraints

- Tests: `"C:/Users/Other user/Desktop/Xyro/.venv/Scripts/python.exe" -m pytest -q` (run from the worktree root) and `node --test "tests/js/*.test.mjs"`. Every new behaviour gets a test that fails first.
- Never start the Xyro site on port 8800 or load a model: the live site and the GPU are in use. Test servers, if needed, use `TestClient(app, base_url="http://127.0.0.1")` without `with`.
- Every new `/api/*` route needs the site token (`check(request)`); new file paths are validated (no `..`, no escaping the project folder, never `.xyro`).
- All page text set with `textContent` (never `innerHTML` with model or user text), except design HTML, which only ever goes into sandboxed iframes (`sandbox="allow-scripts"`, never `allow-same-origin`).
- Plain English in the UI; follow the existing code style; no new dependencies.

## Review Focus

1. A design frame's script must not be able to read the site's token or call `/api` (sandbox without same-origin).
2. Design project and frame names with `..`, slashes or reserved names must be refused.
3. A subagent that switches models must leave the parent's next step on the parent's model.
4. An agent file with broken frontmatter is skipped with a log line, never a crash.
5. Undo of a frame after several edits returns the version before the last edit.

---

## Part A: Subagents

### Task A1: Agent definitions
**Files:** create `xyro/agents.py`, `agents/explore.md`, `agents/general.md`, `agents/researcher.md`, `agents/designer.md`; test `tests/test_agents.py`.
**Interfaces:** `parse_agent(path) -> dict | None` (`name`, `description`, `tools: list[str] | None`, `model: str`, `body`, `path`); `list_agents() -> list[dict]` (Xyro's `agents/` first, then `CLAUDE_AGENTS_DIR = Path.home()/".claude"/"agents"`; Xyro's names win); `get_agent(name) -> dict | None`. Model names `nano/xyro/pro/max/ultra/inherit` map to ids `xyro-nano/xyro/xyro-pro/xyro-max/xyro-ultra/None`.
- [ ] Tests first (parse, tools list, missing fields skipped, Claude dir read, Xyro wins on clash) → FAIL → implement → PASS → commit.

### Task A2: The `agent` tool
**Files:** `xyro/tools/system.py` (`agent(ctx, agent_type, task)` replaces `delegate`; `save_agent(ctx, name, description, tools, model, body)` asks with kind `"skill"`), `xyro/tools/__init__.py` (`HELPER_BANNED` gets `agent`, `save_agent`), `xyro/agent.py` (`run_helper(agent_def, task)`: system prompt = stable prompt + the agent's body; tools filtered to the agent's list; runs on the agent's model or the parent's; the main loop ensures its own model before every step), stable prompt lists agent types; tests `tests/test_parity.py`/`tests/test_agents.py`.
- [ ] Tests first: unknown type is an error listing the types; tools filtered; helpers can't call `agent`; `save_agent` asks and writes `agents/<name>.md`; model switch: after a subagent on another model, the parent's next request uses the parent's model (fake model manager records `ensure` calls) → FAIL → implement → PASS → commit.

### Task A3: Page bits
**Files:** `web/slash.js` (`/agents`), `web/app.js` (helper card shows the agent's name; `/agents` lists them from `GET /api/agents`), `xyro/server.py` (`GET /api/agents`, token), `tests/js/slash.test.mjs`.
- [ ] Tests first → FAIL → implement → PASS → commit.

## Part B: Xyro Design

### Task B1: Design project store and API
**Files:** create `xyro/design.py` (`DesignStore(root)`: `list_projects()`, `create(name)`, `get(project)`, `save_frame(project, frame, html, device) -> version`, `undo(project, frame)`, `rename/duplicate/delete frame`, `frame_path(project, frame, version=None)`; `make_router(store, check)` with `/api/design/projects`, `/api/design/project/{p}`, `/api/design/frame/{p}/{f}` (GET html, POST undo/rename/duplicate/delete), `/api/design/export/{p}/{f}.png` (headless Edge via `xyro.tools.system.web_screenshot` logic) and `.html`); `xyro/server.py` includes the router; test `tests/test_design.py`.
- [ ] Tests first (create/list; save versions; undo; bad names refused (Review Focus 2); token required; export html) → FAIL → implement → PASS → commit.

### Task B2: Design chats and the `design_frame` tool
**Files:** create `xyro/tools/design.py` (`design_frame(ctx, name, html, device="desktop")`: only when `ctx.session["design_project"]` is set; saves through `DesignStore`; emits `{"type":"design_frame","project","frame","version","device"}`), `skills/design/SKILL.md` (how to make good self-contained HTML designs, variations, using generated images), `xyro/tools/__init__.py` (register; only offered in design chats), `xyro/prompt.py` (design chats get the design skill in their instructions), `xyro/server.py` (`POST /api/design/chat` = a normal chat run with `design_project` set and the selected frame's HTML attached for iteration); tests.
- [ ] Tests first (tool refuses outside design chats; saves a new version and emits the event; offered only in design chats; chat endpoint sets the project) → FAIL → implement → PASS → commit.

### Task B3: The Design page
**Files:** create `web/design.html`, `web/design.js`, `web/design.css`; `web/index.html` (sidebar "🎨 Design" link), `xyro/server.py` (`GET /design` serves the page with the token), `web/slash.js` (`/design` opens it; test in `tests/js/slash.test.mjs`), `tests/test_web.py` (parse check includes `design.js`).
- [ ] Projects list, new project, instruction box with device and variation count, canvas (zoom/pan, frames in sandboxed iframes, select, rename, duplicate, delete, undo, export HTML/PNG), live updates from the chat stream, progress line like the chat page.
- [ ] `scripts/ui_check.mjs` gains a design check (open `/design`, create a project through the API with a hand-written frame, the frame renders, its iframe has no same-origin access). Commit.
