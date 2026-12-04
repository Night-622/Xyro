# One approval per task: plan first, and /auto — design (short)

## Why
The owner was clicking Allow 30 times for one job. He wants one brief plan to approve, after which Xyro
works without asking, asking again only for things outside that plan; and an `/auto` mode where an
approved plan lets Xyro do anything inside it, with extreme things (changing Xyro itself, folders the plan
doesn't name) only when the plan names them in bold.

## Decided by the owner
- One brief plan (what it wants to do) → one approval; ask again only for something out of context.
- `/auto <task>`: one plan, then it may change and do anything; changing itself or unrelated files and
  folders only if the plan names them in **bold** (e.g. **Xyro itself**, **Project 10 (roblox)**).

## How (builder's calls)
- `submit_plan(plan)` works in any chat (not only Plan mode). Approving it creates a **grant** on the chat:
  the folders named in the plan (paths in backticks or parentheses), plus the chat's project folder and
  Xyro Files; `self` if a bold item names Xyro itself/its structure/code/engine (bold "Xyro Files" or
  "Xyro Design" don't); `auto` if the task was started with `/auto`.
- `xyro/grants.py` (pure): `parse_plan(text) -> {folders, self}`, `covers(grant, kind, path) -> bool`.
  - Normal grant: writes/moves and commands whose folder is inside the grant.
  - Auto grant: also deletes and MCP calls inside it; self-edits and new skills/agents only with `self`.
  - Never: drive roots, Windows, Program Files or the home folder itself as granted folders; Xyro's
    private data stays refused by the tools before any approval.
- The runner's approval function consults the grant first (site and phone chats; API keys keep their
  own policies): covered → `approval_auto` event ("allowed by your plan"), no card.
- A grant lasts until the owner's next message (new request → new plan), or "End plan".
- Plan approvals may be answered from the phone.
- Prompt: before the first change, send a brief plan (2–6 steps, folders in backticks, places outside the
  project in bold with their path, **Xyro itself** in bold only when needed).
- Page: plan card shows the plan; a banner while a grant is active with End plan; `/auto` slash command.

## Anti-goals
- A plan that names `C:\` (or the home folder) granting everything.
- Self-changes without an explicit bold mention in an approved /auto plan.
- Grants carrying over to a new request.
