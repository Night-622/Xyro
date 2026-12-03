# Xyro does what Claude Code does — design

## Why
The owner wants Xyro "as similar to [Claude Code] as possible in features and compatibility",
and able to improve itself with his permission. He handed over the how ("do whatever you want
to improve the structure").

## Goals
- Xyro has the working tools Claude Code has, adapted to a local PC and local models.
- It reads the same formats Claude uses, so things move between them: `SKILL.md` skills
  (including `%USERPROFILE%\.claude\skills`), MCP servers configured in Claude's `mcpServers`
  JSON format, and a project instruction file (`XYRO.md`, falling back to `CLAUDE.md`).
- Xyro can propose changes to its own code, skills and settings; nothing applies until the owner
  approves the exact diff, tests run before it's kept, and one click rolls it back.

## Non-goals
- Hooks, scheduled tasks, notebooks: not asked for, little use on this PC yet.
- The API keys and the UI navigation work: separate pieces, next.

## Anti-goals
- A self-edit that can loosen its own approval rules, or that applies without a click.
- Tools that run commands, write outside the user's folders or call MCP servers without asking.

## Approaches considered
- **MCP:** the official `mcp` Python package, or a small built-in stdio JSON-RPC client.
  Chosen: built-in (initialize, tools/list, tools/call over stdio, about 150 lines). No new
  dependency, and Xyro only needs the client side.
- **Self-edit:** a git branch per change, or edits on the working tree with git as the record.
  Chosen: working tree plus a commit per approved change; rollback is `git revert`. Branches
  would leave the running site on code that isn't checked out.
- **Helper agents:** a second llama-server, or the same model in a fresh context.
  Chosen: same model, fresh context. Only one model fits in memory.

## Design
1. **Ask the user** (`ask_user`): a question with 2–4 clickable options, optional
   multi-select, and always an "Other" box. Waits like an approval; allowed in Plan mode.
2. **Find files by pattern** (`glob_files`): recursive glob, newest first.
3. **Background commands:** `run_command(background=true)` returns a job id;
   `command_output(job_id)` returns new output and whether it finished; `stop_command(job_id)`.
   Starting one still asks.
4. **Helper agents** (`delegate`): runs a task in a fresh context on the current model and
   returns its final answer. Helpers can't delegate. Their approvals still come to the owner.
5. **Web page screenshots** (`web_screenshot`): headless Microsoft Edge renders a page to PNG,
   which vision models can look at.
6. **Project folders:** a chat can be pointed at a folder (`/project <path>`, one approval).
   Relative paths resolve there and writes inside it no longer ask. Its `XYRO.md` (or
   `CLAUDE.md`) is added to the chat's context note.
7. **Slash commands** in the message box: `/mini /xyro /max /ultra`, `/plan`,
   `/effort <level>`, `/compact`, `/clear`, `/project <path>`, `/undo`, `/skills`,
   `/<skill-name> <message>`, `/help`.
8. **Shrinking long chats:** when the last request used more than 75 % of the model's
   context, older turns are summarised by the model into one note, keeping the latest turns
   and the to-do list. `/compact` does it on demand.
9. **Undo checkpoints:** before any tool changes a file, its old contents (or "did not exist")
   are saved under `.xyro/checkpoints/<chat>/<turn>/`. Each reply that changed files gets an
   **Undo these changes** button.
10. **MCP servers:** `config/mcp.json` in Claude's format
    (`{"mcpServers": {"name": {"command", "args", "env"}}}`). Xyro starts each server, lists
    its tools as `mcp__<server>__<tool>`, and asks before every call unless "always allow in this
    chat" was clicked.
11. **Claude skills:** skills are also read from `%USERPROFILE%\.claude\skills`, read-only.
12. **Self-improvement** (`propose_change`): Xyro proposes edits to files under `xyro/`,
    `web/`, `skills/`, `config/`, `scripts/` or `tests/`, with a summary. The owner sees the diff on
    an approval card. On approve: apply, run the test suite, commit as `Xyro self-edit: …` if it
    passes, or restore the files and report the failure if not. Protected and always refused:
    `xyro/selfedit.py`, `xyro/tools/base.py`, and the approval code in `xyro/server.py`.
    A **Roll back last self-edit** action reverts the latest such commit. Python changes need a
    site restart, offered by a **Restart Xyro** button.

## Left to the builder
Card styling, the compaction summary prompt, how many recent turns to keep, and the MCP
timeout values.
