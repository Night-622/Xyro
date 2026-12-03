# Xyro does what Claude Code does — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Xyro Claude Code's working tools and formats (questions, globbing, background commands, helper agents, screenshots, project folders with XYRO.md/CLAUDE.md, slash commands, compaction, undo checkpoints, MCP, Claude skills) and approval-gated self-improvement.

**Architecture:** New tools follow the existing `Tool`/`ToolContext` pattern in `xyro/tools/`. Things that wait for the user (questions, self-edits) reuse the approval pattern: a future in the server, an event to the page, an answer endpoint. New modules: `xyro/checkpoints.py`, `xyro/compact.py`, `xyro/mcp.py`, `xyro/selfedit.py`, `web/slash.js`.

**Tech Stack:** Python 3.14, FastAPI, httpx, pytest; vanilla JS ES modules, `node --test` for the slash parser; Microsoft Edge (headless) for screenshots; git.

**Spec:** `docs/superpowers/specs/2026-12-03-claude-parity-design.md`

## Global Constraints

- No new Python or JS dependencies.
- Anything that runs a command, writes outside Xyro Files or the chat's project folder, deletes, calls an MCP tool, or changes Xyro itself asks first. Deletes, plans and self-edits never get "always allow".
- Self-edits only touch `xyro/`, `web/`, `skills/`, `config/`, `scripts/`, `tests/`; never `xyro/selfedit.py`, `xyro/tools/base.py`, or the block between `# --- approvals (protected) ---` and `# --- end approvals ---` in `xyro/server.py`.
- Tests: `.venv\Scripts\python -m pytest -q` and `node --test tests/js/`.

## Review Focus

1. A chat stopped while a question or self-edit card is waiting must not hang: Stop answers every pending question with "no answer" and every approval with "no".
2. Compaction must never split an assistant tool call from its tool results (llama-server rejects orphaned tool messages).
3. Undo after several edits to the same file in one turn restores the version from before the turn, not an intermediate one.
4. An MCP server that fails to start, or a command name that only exists as `.cmd` (`npx`), must not stop the site from starting; its tools are just missing, with the reason in the log.
5. A self-edit whose tests fail leaves the working tree exactly as it was (including files the edit created).

---

### Task 1: Ask the user (`ask_user`)

**Files:** Modify `xyro/tools/base.py` (ToolContext.ask), `xyro/tools/system.py`, `xyro/server.py`, `web/app.js`, `web/style.css`. Test `tests/test_parity.py`.

**Interfaces:**
- Produces: `ToolContext.ask: Callable[[str, list[dict], bool], Awaitable[dict]] | None = None` — (question, options `[{label, description}]`, multi) → `{"answers": [labels], "other": str}`.
- Produces: tool `ask_user(question: str, options: list[dict], multi_select: bool = False)`, `read_only=True`. Returns `"The user chose: A, B"` and/or `"The user wrote: …"`; error when options are not 2–4 or `ctx.ask` is None.
- Produces: event `{"type":"question","id","question","options","multi"}`; endpoint `POST /api/answer/{qid}` body `{"answers": [...], "other": ""}`. `/api/stop/{sid}` resolves open questions with `{"answers": [], "other": ""}`.

- [ ] Step 1: tests `test_ask_user_returns_choice` (fake ask → `{"answers":["Blue"],"other":""}` → text contains "Blue"), `test_ask_user_needs_two_to_four_options`, `test_ask_user_allowed_in_plan_mode` (`"ask_user"` in `tools_for(True, True)` names).
- [ ] Step 2: run → FAIL. Step 3: implement (server keeps `QUESTIONS: dict[str, Future]`; page card: one button per option for single choice, checkboxes plus Send for multi, an "Other…" text box with Send). Step 4: suite → PASS.
- [ ] Step 5: commit `Xyro can ask the user questions with choices`.

### Task 2: `glob_files` and background commands

**Files:** Modify `xyro/tools/files.py`, `xyro/tools/system.py`. Test `tests/test_parity.py`.

**Interfaces:**
- Produces: `glob_files(pattern: str, path: str = ".")` (read-only): matches newest first, skipping `SKIP_DIRS`, capped at 300.
- Produces: `run_command(..., background: bool = False)`; background returns `"Started job <id>"`. `command_output(job_id: str)` (read-only) returns output since the last call plus `running` or `finished (exit N)`. `stop_command(job_id: str)`. Jobs live in a module-level `JOBS` dict.

- [ ] Step 1: tests `test_glob_newest_first`, `test_background_job_output` (approve → `background=True`, `Write-Output hello`; poll `command_output` up to 20 s until "finished" and "hello"), `test_stop_command_kills` (`Start-Sleep 60` → stop → output says finished within 5 s).
- [ ] Step 2: FAIL. Step 3: implement (asyncio subprocess, reader task appending to a buffer). Step 4: PASS. Step 5: commit `glob_files and background commands`.

### Task 3: Undo checkpoints

**Files:** Create `xyro/checkpoints.py`. Modify `xyro/tools/base.py` (`ToolContext.checkpoint: Callable[[Path], None] | None`, method `save_checkpoint(path)`), every modifying tool in `files.py` (call `ctx.save_checkpoint(p)` after approval, before the change), `xyro/server.py`, `web/app.js`. Test `tests/test_checkpoints.py`.

**Interfaces:**
- Produces: `class Checkpoints(root: Path)` with `save(sid: str, turn: int, path: Path) -> None` (first save of a path in a turn wins; a folder over 200 MB is recorded as `too-big`), `restore(sid: str, turn: int) -> list[str]`, `changed(sid: str, turn: int) -> list[str]`. Stored in `<workspace>\.xyro\checkpoints\<sid>\<turn>\` with `manifest.json`.
- Produces: `session["turn"]` incremented per user message; event `{"type":"checkpoint","turn":n,"files":[…]}` after a run that changed files; `POST /api/undo/{sid}/{turn}` → `{"restored": [...]}`.

- [ ] Step 1: tests `test_restore_overwritten_file`, `test_restore_removes_new_file`, `test_restore_deleted_folder`, `test_two_edits_one_turn_restore_original` (Review Focus 3), `test_tools_checkpoint_before_write` (write_file through a ctx with `Checkpoints` → restore → original content).
- [ ] Step 2: FAIL. Step 3: implement; the page shows **Undo these changes** under a reply that changed files. Step 4: PASS. Step 5: commit `Undo checkpoints for every file Xyro changes`.

### Task 4: Project folders, XYRO.md/CLAUDE.md, Claude skills

**Files:** Modify `xyro/tools/base.py` (resolve/in_workspace honour `session["project"]`), `xyro/prompt.py` (`chat_context(cfg, project: Path | None = None)`), `xyro/tools/system.py` (`CLAUDE_SKILLS_DIR = Path.home() / ".claude" / "skills"`; `list_skills`/`load_skill` read it after `skills/`, local names win), `xyro/server.py` (`POST /api/project/{sid}` `{"path": ...}` sets the project and rebuilds `session["context"]`). Test `tests/test_parity.py`.

**Interfaces:**
- Produces: `ToolContext.project -> Path | None`; relative paths resolve inside it when set; `allow_write` is free inside the workspace or the project.
- Produces: `chat_context` adds `# Project: <path>` and the project's `XYRO.md` (else `CLAUDE.md`), and the workspace's `XYRO.md` if present.

- [ ] Step 1: tests `test_relative_paths_use_project`, `test_write_inside_project_needs_no_approval`, `test_context_reads_xyro_md`, `test_context_falls_back_to_claude_md`, `test_claude_skills_are_listed` (monkeypatch `CLAUDE_SKILLS_DIR` to a tmp dir with one skill).
- [ ] Step 2: FAIL. Steps 3–4: implement → PASS. Step 5: commit `Project folders, XYRO.md/CLAUDE.md and Claude skills`.

### Task 5: Shrinking long chats

**Files:** Create `xyro/compact.py`. Modify `xyro/agent.py` (track `prompt_n + predicted_n` from the final timings; compact before the next request when above 75 % of `effective_ctx(spec)`), `xyro/models.py` (`effective_ctx(spec) -> int`, the 8192 cap for streamed models moved here). Test `tests/test_compact.py`.

**Interfaces:**
- Produces: `split_for_compaction(messages: list[dict], keep_user_turns: int = 2) -> tuple[list[dict], list[dict]]` — the recent part always starts at a `user` message, so no tool result is separated from its call.
- Produces: `async compact(agent, session, model_id) -> str` — asks the model (effort none) to summarise the old part (goals, decisions, files touched, open to-dos), then sets `session["messages"] = [{"role":"user","content":"[Summary of the earlier conversation]\n" + summary}] + recent`. Chat requests with `"command": "compact"` run only this.

- [ ] Step 1: tests `test_split_keeps_tool_pairs` (assistant tool_calls + tool result straddling the cut point stay together, Review Focus 2), `test_split_short_chat_keeps_everything`, `test_effective_ctx_caps_streamed_models`.
- [ ] Step 2: FAIL. Steps 3–4 → PASS. Step 5: commit `Shrink long chats automatically and with /compact`.

### Task 6: Slash commands

**Files:** Create `web/slash.js`, `tests/js/slash.test.mjs`. Modify `web/app.js`, `xyro/server.py` (`GET /api/skills`).

**Interfaces:**
- Produces: `parseSlash(text: string, skillNames: string[]) -> {action, arg, rest} | null`. Actions: `model` (`/mini /xyro /max /ultra`, arg = model id), `plan`, `effort` (arg level), `compact`, `clear`, `project` (arg path), `undo`, `skills`, `help`, `skill` (arg name, rest = message), `unknown`. Non-slash text → `null`.

- [ ] Step 1: tests in `slash.test.mjs` for each action, `/effort turbo` → `unknown`, `/roblox-luau make a part` → `{action:"skill", arg:"roblox-luau", rest:"make a part"}`, and plain text → `null`.
- [ ] Step 2: `node --test tests/js/` → FAIL. Step 3: implement; `send()` runs the action (skill → sends `Use the <name> skill. <rest>`; `/help` shows the list in the chat; `/skills` lists from the API). Step 4: PASS. Step 5: commit `Slash commands`.

### Task 7: Helper agents (`delegate`)

**Files:** Modify `xyro/tools/__init__.py` (`tools_for(model_media, plan_mode, helper=False)`: helpers get no `delegate`, `ask_user`, `submit_plan`, `propose_change`), `xyro/tools/base.py` (`ToolContext.run_helper: Callable[[str, bool], Awaitable[str]] | None`), `xyro/tools/system.py`, `xyro/agent.py` (Agent sets `run_helper`: a fresh session, `helper=True`, events forwarded as `{"type":"helper", "event": ev}`, returns the final text), `web/app.js` (a collapsible "Helper" card). Test `tests/test_parity.py`.

- [ ] Step 1: tests `test_helpers_cannot_delegate_or_ask`, `test_delegate_returns_helper_answer` (fake `run_helper` → `"found 3 files"`).
- [ ] Step 2: FAIL. Steps 3–4 → PASS. Live: ask Mini to "use a helper to count the .lua files in Xyro Files" and check a helper card appears. Step 5: commit `Helper agents`.

### Task 8: Web page screenshots

**Files:** Modify `xyro/tools/system.py`. Test `tests/test_parity.py`.

**Interfaces:**
- Produces: `web_screenshot(url: str, width: int = 1280, height: int = 900)` (read-only): runs `msedge.exe --headless=new --disable-gpu --hide-scrollbars --window-size=W,H --screenshot=<out> <url>` (Edge from `Program Files (x86)\Microsoft\Edge\Application`), saves to `Xyro Files\screenshots\`, returns the image in `images` and `files`. Only `http`, `https` or `file` URLs.

- [ ] Step 1: tests `test_screenshot_local_page` (a tmp HTML file → PNG over 1 KB; skip if Edge is missing), `test_screenshot_refuses_other_schemes` (`javascript:alert(1)` → error).
- [ ] Steps 2–4: FAIL → implement → PASS. Step 5: commit `Web page screenshots`.

### Task 9: MCP servers

**Files:** Create `xyro/mcp.py`, `tests/fixtures/fake_mcp.py`, `config/mcp.json` (`{"mcpServers": {}}`). Modify `xyro/tools/__init__.py` (`tools_for` adds `HUB.tools()`), `xyro/server.py` (start/stop the hub in the lifespan), `README.md`. Test `tests/test_mcp.py`.

**Interfaces:**
- Produces: `class MCPServer(name, command, args=(), env=None)` with `async start()`, `async list_tools() -> list[dict]`, `async call(tool, arguments) -> ToolResult`, `async stop()`. JSON-RPC 2.0 over stdio with newline-delimited messages: `initialize` (protocolVersion `"2025-06-18"`, clientInfo `{"name":"xyro"}`), `notifications/initialized`, `tools/list`, `tools/call`. The command is resolved with `shutil.which` so `npx` finds `npx.cmd`.
- Produces: `class MCPHub` with `async load(path: Path)` (failures logged to `<workspace>\.xyro\mcp.log`, Review Focus 4), `tools() -> list[Tool]` named `mcp__<server>__<tool>`, each asking `ctx.approve(..., "mcp")` before calling. Module-level `HUB = MCPHub()`.

- [ ] Step 1: tests `test_fake_server_lists_and_calls` (start `fake_mcp.py` with its `echo` tool, list → `echo`, call → `"echo: hi"`), `test_bad_server_is_skipped` (command `does-not-exist` → `HUB.tools()` empty, no exception), `test_mcp_tool_asks_first` (approve → False → error result).
- [ ] Steps 2–4: FAIL → implement → PASS. Step 5: commit `MCP servers in Claude's mcpServers format`.

### Task 10: Self-improvement with approval

**Files:** Create `xyro/selfedit.py`. Modify `xyro/tools/system.py` (`propose_change` tool), `xyro/server.py` (mark the approvals block with the protected markers; `approve` never auto-allows `self_edit`; `POST /api/selfedit/rollback`; `POST /api/restart`), `web/app.js` (diff shown in the approval card; **Roll back last self-edit** and **Restart Xyro** buttons in the sidebar). Test `tests/test_selfedit.py`.

**Interfaces:**
- Produces: `check_change(rel_path: str, old: str | None, new: str) -> str | None` — the reason a change is refused, or None.
- Produces: `async propose(ctx, summary: str, changes: list[dict], repo: Path = ROOT, test_cmd: list[str] | None = None) -> ToolResult`. A change is `{path, content}` (whole file) or `{path, old_text, new_text}`. It builds a unified diff, asks `ctx.approve("Change Xyro itself: <summary>", diff, "self_edit")`, applies, runs `test_cmd` (default the pytest suite, 300 s), then `git add` + `git commit -m "Xyro self-edit: <summary>"`, or restores every touched file (deleting new ones) and returns the test output tail.
- Produces: `rollback(repo: Path = ROOT) -> str` — `git revert --no-edit HEAD` if HEAD's subject starts with `Xyro self-edit:`, else an explanation.

- [ ] Step 1: tests (in a tmp git repo): `test_refuses_outside_allowed_dirs`, `test_refuses_protected_file`, `test_refuses_protected_block_change`, `test_approved_change_is_committed`, `test_failed_tests_restore_everything` (Review Focus 5, `test_cmd` = a failing python one-liner, including a newly created file), `test_declined_change_touches_nothing`, `test_rollback_reverts_last_self_edit`.
- [ ] Steps 2–4: FAIL → implement → PASS. Live: ask Xyro Mini to add a one-line skill tip via `propose_change`, approve, check the commit, roll it back.
- [ ] Step 5: commit `Xyro can improve itself, with approval, tests and rollback`.
