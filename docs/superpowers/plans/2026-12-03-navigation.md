# An easier-to-navigate Xyro site — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Search, group, rename and pin chats; a Ctrl+K command palette and shortcuts; jump around long chats; collapsible sidebar; file breadcrumbs.

**Architecture:** Pure logic in `web/nav.js` (tested with `node --test`), wired into `web/app.js`. Small token-protected endpoints in `xyro/server.py` for rename/pin, search and reveal.

**Tech Stack:** vanilla JS ES modules, node --test; FastAPI + pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-navigation-design.md`

## Global Constraints

- No new dependencies, no build step.
- Shortcuts never fire while typing, except Ctrl+K, Ctrl+B and Esc; never override Ctrl+N/T/W.
- Every new `/api/*` endpoint needs the site token.

## Review Focus

1. A chat title with HTML in it (`<img onerror=…>`) must show as text everywhere (list, palette, search results).
2. Searching with regex characters (`(`, `*`, `\`) must not error.
3. Alt+↑/↓ at the top/bottom of the list stays put.
4. Renaming to an empty title keeps the old one.
5. Old chats without `pinned`/`source` still list.

---

### Task 1: Pure navigation helpers

**Files:** Create `web/nav.js`, `tests/js/nav.test.mjs`.

**Interfaces:**
- `groupChats(list, now: Date) -> [{label, chats}]` — labels in order Pinned, Today, Yesterday, Last 7 days, Older; empty groups dropped; `updated` is seconds since epoch.
- `fuzzyScore(query, text) -> number` — 0 when not every query character appears in order (case-insensitive); higher for consecutive matches and word starts; plain substring beats scattered.
- `matchShortcut(e, typing) -> string | null` — action names: `palette` (Ctrl+K), `sidebar` (Ctrl+B), `close` (Esc), `new` (Alt+N), `prev`/`next` (Alt+↑/↓), `focus` (`/`), `help` (`?`); only `palette`, `sidebar`, `close` when `typing`.

- [ ] Step 1: tests for each (grouping across midnight, pinned first, empty groups dropped, Review Focus 5 missing fields; fuzzy order; shortcuts while typing and not).
- [ ] Steps 2–4: `node --test "tests/js/*.test.mjs"` FAIL → implement → PASS. Step 5: commit.

### Task 2: Rename, pin, search, reveal endpoints

**Files:** `xyro/server.py`; test `tests/test_nav_api.py`.

**Interfaces:**
- `PATCH /api/session/{sid}` body `{title?, pinned?}`: empty/whitespace title ignored (Review Focus 4); title cut to 80 chars.
- `GET /api/sessions` adds `pinned` and `source` (defaults False / "site").
- `GET /api/search?q=` → up to 30 `{id, title, snippet, updated}`; case-insensitive plain-text match (no regex, Review Focus 2) over title and message text.
- `POST /api/reveal` body `{path}` → opens Explorer on a folder inside the workspace (not `.xyro`).

- [ ] Steps 1–4: tests (token required; rename; empty title kept; pin listed; search finds message text and handles `(*\`; reveal refuses outside) → FAIL → implement → PASS. Step 5: commit.

### Task 3: Chat list, palette and shortcuts in the page

**Files:** `web/app.js`, `web/index.html`, `web/style.css`.

- [ ] Search box above the list; grouped list with pin ☆/★, rename (double-click), API badge; palette overlay (Ctrl+K, arrows, Enter, Esc); shortcuts via `matchShortcut`; `?` shows a shortcut sheet; all text set with `textContent` (Review Focus 1).
- [ ] Check with headless-Edge screenshots (list, palette via `#palette`) and the page-script test. Commit.

### Task 4: Long chats, sidebar collapse, file breadcrumbs

**Files:** `web/app.js`, `web/index.html`, `web/style.css`.

- [ ] Jump-to-latest button; "Your messages" outline; ☰ collapse with Ctrl+B, remembered; overlay under 800 px; breadcrumbs and Open in Explorer in the files panel.
- [ ] Screenshots at 1400 and 700 px wide; page-script test. Commit.
