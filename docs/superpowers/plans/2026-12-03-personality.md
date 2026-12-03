# Personality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each model gets the name and personality it chose, with moods it can express and carry over; one Settings switch (default on) turns it all off.

**Architecture:** `xyro/personality.py` owns the persona files (`config/personalities/<id>.md`), the settings file and the mood file, and applies chosen names to the live `ModelSpec`s (originals kept for "off"). The prompt adds a "Who you are" section; a `feel` tool records moods; the runner prepends last time's mood to a new chat's first message (cache-friendly: never changes earlier messages). The page gets a ⚙ Settings panel, mood lines and dynamic slash commands.

**Tech Stack:** Python 3.14 (FastAPI, pytest), vanilla JS ES modules (`node --test`).

**Spec:** `docs/superpowers/specs/2026-12-03-personalities-design.md`

## Global Constraints
- Feature name in the UI: **Personality**; default **on**; switch in **⚙ Settings**.
- API model ids (`xyro-nano`, `xyro`, `xyro-pro`, `xyro-max`, `xyro-ultra`) never change; old commands `/nano /xyro /pro /max /ultra` keep working.
- Rules kept even when moody: never claim work it didn't do; approvals unchanged; Stop still stops.
- Subagents (helpers) get no personality and no `feel` tool.
- Off = original names, no personality text, no `feel`, no mood lines; saved moods kept.
- New `/api/*` routes need the site token. Page text via `textContent`.

## Review Focus
1. A persona file with broken frontmatter or a missing body: that model keeps its original name, no crash (test in Task 1).
2. Two personas choosing the same command, or one equal to an existing slash command (`/plan`, `/help`…): the clashing one keeps its old command (Task 1).
3. Turning Personality off and on while the site runs restores the original names at once (Task 1, Task 3).
4. A mood text with newlines or 2,000 characters: stored trimmed to one line, 200 chars (Task 2).
5. `moods.json`/`settings.json` corrupt or missing: defaults (on, no mood), no crash (Task 1).

---

### Task 1: Persona files, settings and names
**Files:** create `xyro/personality.py`, `config/personalities/{xyro-nano,xyro,xyro-pro,xyro-max}.md` (from the interview; `xyro-ultra.md` when its answer arrives); test `tests/test_personality.py`.
**Interfaces (produces):**
- `load_personas(folder: Path = PERSONA_DIR) -> dict[str, dict]` — model id → `{"name", "command", "personality", "moods": list[str], "sulk", "refuse", "first_words"}`; bad files skipped with a log line.
- `settings(cfg) -> dict` / `save_settings(cfg, data: dict) -> dict` — `.xyro/settings.json`, default `{"personality": True}`.
- `enabled(cfg) -> bool`.
- `apply(cfg) -> None` — when enabled, each model with a persona gets `display = name`, `command = "/" + command`; when off, the originals (remembered on first call) come back. Clashing commands keep the original.
- `persona(cfg, model_id) -> dict | None` — None when off or none.
- [ ] Tests: parse a file; broken file skipped; apply on/off/on restores; clash keeps old command; corrupt settings → on → FAIL → implement → PASS.

### Task 2: Prompt, `feel` tool, carried-over mood
**Files:** `xyro/prompt.py` (identity line uses the persona; "# Who you are" section with personality, moods, sulk/refuse lines and the three rules; the media hint lists current display names), `xyro/tools/system.py` (`feel(ctx, mood, why="")` saves `{mood, why, time}` under the model id in `.xyro/moods.json`, emits `{"type": "mood", "model": display, "mood", "why"}`), `xyro/tools/__init__.py` (`feel` in `HELPER_BANNED`; `tools_for(..., personality=False)` drops it when off), `xyro/agent.py` (passes `personality=enabled(cfg)`), `xyro/runner.py` (new chat's first user message gets `[How you felt at the end of your last chat: <mood> — <why>]` when on; `record()` keeps mood events); `xyro/personality.py` (`last_mood(cfg, model_id) -> dict | None`, `save_mood(cfg, model_id, mood, why) -> dict`).
- [ ] Tests: prompt contains the persona text when on and not when off; helpers never get `feel`; `feel` stores and emits; mood trimmed (Review Focus 4); first message of a new chat carries the last mood, later messages don't → FAIL → implement → PASS.

### Task 3: Settings API and page
**Files:** `xyro/server.py` (`GET/POST /api/settings` with token; POST re-runs `apply`; startup calls `apply`; `/api/models` adds `greeting` = persona's first words), `web/index.html` (⚙ Settings sidebar button + panel), `web/app.js` (panel with the Personality switch; mood line on replies; empty chat shows the greeting; reload models after toggling), `web/slash.js` (`parseSlash(text, skillNames, models=[])` also matches each model's `command`), `tests/js/slash.test.mjs`, `tests/test_personality.py` (API: token, toggle changes `/api/models` names).
- [ ] Tests → FAIL → implement → PASS → `ui_check.mjs` on the live site after restart → commit.
