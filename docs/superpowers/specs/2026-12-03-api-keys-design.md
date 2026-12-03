# API keys for the full Xyro — design

## Why
The owner wants to use Xyro from his own apps, scripts and a future Roblox Studio plugin, with API
keys he creates on the site. He chose **the full Xyro** (tools, files, skills, memory), not just
the raw model.

## Goals
- The owner creates, names and revokes keys on the site. A key is shown once; only its hash is stored.
- Two ways in, both on the same port as the site (`127.0.0.1:8800`), both needing a key:
  1. **OpenAI-compatible** `POST /v1/chat/completions` and `GET /v1/models`, so existing tools work
     with just a base URL and a key (OpenAI SDKs, VS Code extensions such as Continue or Cline).
     The model name picks the Xyro model (`xyro-mini`, `xyro`, `xyro-max`, `xyro-ultra`).
     Without `tools` in the request, **the full Xyro agent** answers (it uses its own tools);
     with `tools`, the request goes **straight to the model**, so the client's own agent loop
     (Cline, Continue) keeps working.
  2. **Xyro-native** `POST /v1/xyro/chat`: the same event stream the site uses (progress, tool
     cards, questions, approvals), with sessions, effort, plan mode and project folders.
- Approvals stay with the owner. Each key has a policy:
  - `deny` (default): anything that would ask is refused, and the model is told why.
  - `ask`: the approval appears on the site in a **Waiting for you** panel, and native-API callers
    can also answer it. Unanswered after 10 minutes means no.
  - `trusted`: writes and commands run without asking. Deletes, self-edits and plans still ask on
    the site, as with `ask`.
- API chats are saved like site chats, tagged with the key's name, so the owner can read them later.

## Non-goals
- Exposing Xyro beyond this PC (it stays bound to 127.0.0.1); per-key rate limits; billing.

## Anti-goals
- A key that can approve deletes or self-edits for itself.
- A key that is stored in plain text, or one that keeps working after it's revoked.

## Approaches considered
- **Separate API server/port** vs **same app**: same app. One process holds the one model, so
  the busy-model rule and the model manager stay shared.
- **OpenAI-compatible only** vs **native only**: both. Compatibility gets existing tools working
  today; the native stream is what a Roblox plugin or custom app needs for progress and questions.
- **Full agent for every OpenAI request** vs **pass through when the client sends tools**: pass
  through then, because coding extensions run their own tool loop and expect plain tool calls.

## Design
1. `xyro/apikeys.py`: keys `xyro_` + 32 random URL-safe characters; store
   `<workspace>\.xyro\api-keys.json` with id, name, sha256 hash, first 8 characters, policy,
   created, last_used. Compare hashes in constant time.
2. The chat runner is pulled out of `/api/chat` into one function both the site and the API use.
3. Site: a **Keys** panel (create → copy once; list; change policy; revoke) and the **Waiting for
   you** panel for approvals from API chats.
4. `docs/api.md`: curl, Python (`openai` and plain `httpx`), Luau (`HttpService`) examples.

## Left to the builder
Panel styling, the exact SSE framing of OpenAI chunks, error message wording.
