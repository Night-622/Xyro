# Xyro for VS Code — design (approved 2026-12-04)

## Why
The owner codes in VS Code and wants Xyro there the way Claude Code is: a chat panel that works on the
open folder, without switching to the browser. Continue/Cline already work with Xyro's OpenAI endpoint,
but they can't show Xyro's own tools, approvals, questions, progress, personality or undo.

## Goals
- **Chat panel** in its own activity-bar view ("Xyro"): streamed replies (Markdown), thinking (collapsed),
  tool cards, the live progress line (loading %, reading % and time left, writing speed), Stop.
- **Model picker** with each model's current name (Personality names when on), from the API.
- **Context:** the chat works in the open workspace folder (`project`); "Ask Xyro" on a selection or file
  (editor right-click and command palette) puts the code into the message box with its path and lines.
- **Approvals and questions** appear as cards in the panel; answered through the API.
- **Changes you can check:** for each file Xyro writes or edits, a "View diff" button opens VS Code's diff
  (before vs after); a reply that changed files gets "Undo these changes".
- **Setup:** "Xyro: Set API key" stores the key in VS Code's SecretStorage; the site address is a setting
  (default `http://127.0.0.1:8800`). Status bar item: model and state.
- Chats persist per workspace (session id) and "New chat" starts another.

## Non-goals
Inline completions (ghost text), multiple simultaneous chats, a marketplace release.

## Anti-goals
- The API key in settings.json, logs or the webview's HTML (it lives in SecretStorage and is only used
  by the extension host; the webview never sees it).
- Webview content injection: model text is rendered as sanitized Markdown, never raw HTML; the webview
  has a strict Content-Security-Policy (no remote scripts).

## How (builder's calls)
- TypeScript in `integrations/vscode/`, `tsc` build, packaged as a `.vsix` with `@vscode/vsce`, installed
  with `code --install-extension`. No runtime npm dependencies beyond what is bundled; a small Markdown
  renderer and sanitizer bundled or written in.
- Talks to the native stream `POST /v1/xyro/chat` (events: session, loading, reading, speed, text,
  thinking, tool_start, tool_end, question, approval, checkpoint, mood, done…), `/v1/xyro/approval/{id}`,
  `/v1/xyro/answer/{id}`, `/v1/xyro/stop/{sid}`.
- Server additions (Python, with tests): `GET /v1/models` adds `display`, `command`, `greeting`; an undo
  route for API chats (`POST /v1/xyro/undo/{sid}/{turn}`, the key must own the chat).
- Diffs: the extension snapshots a file's text when it sees `tool_start` for write/edit tools on a path in
  the workspace, and shows `vscode.diff(snapshot, file)` after `tool_end`.
- Pure logic (SSE parsing, event-to-view-model, message building, path checks) in modules with no
  `vscode` import, unit-tested with `node --test`.

## Approaches considered
- **Own extension with a webview chat (chosen):** full control, all of Xyro's features.
- Continue/Cline configuration only: already works, but none of Xyro's own features.
- VS Code Chat Participant (`@xyro` in Copilot Chat): needs Copilot Chat installed, less control.
