# An easier-to-navigate Xyro site — design

## Why
The owner asked for a UI that's "easier to move around", then left the details to me. The chat list is
a flat column of cut-off titles with no search; long chats can only be scrolled; there are no
keyboard shortcuts; and the sidebar now carries more buttons (rollback, restart, keys, files).

## Goals
- Find any chat fast: **search** (titles instantly, message text on Enter), **groups by date**
  (Pinned, Today, Yesterday, Last 7 days, Older), **rename**, **pin**, and a small badge on chats that
  came from the API.
- Go anywhere from the keyboard: a **Ctrl+K command palette** (chats, models, Plan mode, effort,
  Xyro Files, API keys, new chat, restart) with fuzzy matching, plus shortcuts:
  Alt+N new chat, Alt+↑/↓ previous/next chat, Ctrl+B sidebar, `/` focus the message box,
  Esc close whatever is open, `?` (in an empty box) shows the shortcuts.
- Move around long chats: a **Jump to latest** button when scrolled up, and a **Your messages**
  outline in the top bar that jumps to any of your earlier messages.
- More room when wanted: the sidebar collapses (☰ or Ctrl+B); under 800 px wide it overlays.
- Files panel: clickable **breadcrumbs** and **Open in Explorer**.

## Non-goals
Themes, mobile app, drag-and-drop chat folders.

## Anti-goals
Shortcuts that fire while typing in the message box (except Ctrl+K, Ctrl+B and Esc), or that
override the browser's own keys (Ctrl+N, Ctrl+T, Ctrl+W).

## Approaches
- **A framework (React/Vue)** vs **keep vanilla JS**: vanilla. The site is small, has no build step,
  and the tests already check the scripts as ES modules.
- **Search in the browser only** vs **a server endpoint**: titles in the browser (instant), message
  text through `GET /api/search?q=` (chats live on disk; the browser only has the list).

## Design
- `web/nav.js` (pure, tested with `node --test`): `groupChats(list, now)`, `fuzzyScore(query, text)`,
  `paletteItems(state)`, `matchShortcut(event, typing)`.
- Server: `PATCH /api/session/{id}` (`title`, `pinned`), `GET /api/search?q=` (title and message text,
  newest first, with a snippet), `/api/sessions` returns `pinned` and `source`; `POST /api/reveal`
  opens a workspace folder in Explorer. All need the site token.

## Left to the builder
Exact styling, palette size, snippet length.
