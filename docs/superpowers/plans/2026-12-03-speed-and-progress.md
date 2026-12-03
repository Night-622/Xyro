# Faster models and live progress — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ultra runs from the E: NVMe; every model streams real load/read/write progress to the site; fixed instructions are read once and saved to disk; each model uses its measured-fastest settings.

**Architecture:** Progress comes from llama-server itself: `/models/sse` for loading, `return_progress` for prompt reading, `timings_per_token` for writing. The site adds a heartbeat while nothing else arrives. The system prompt is split into a stable part (cached to disk with llama-server slot save/restore, keyed by a hash) and a per-chat context note that rides on the first user message.

**Tech Stack:** Python 3.14 (.venv), FastAPI, httpx, pytest; llama-server `ee46715`; vanilla JS.

**Spec:** `docs/superpowers/specs/2026-12-03-speed-and-progress-design.md`

## Global Constraints

- Every progress figure comes from llama-server; nothing is estimated except "time left", which is computed from measured rates.
- No new Python or JS dependencies.
- Changes must not slow Mini, Xyro or Max (compare against `docs/benchmarks.md`).
- One chat model in memory at a time; llama-server runs with one slot (`-np 1`).
- Saved prompt caches live in `<workspace>\.xyro\prompt-cache\`.
- Run tests with `.venv\Scripts\python -m pytest -q` from the repo root.

## Review Focus

1. A model that dies while loading must show its error at once, not a progress bar frozen at 63 %.
2. A prompt that is fully cached (processed == cache == total) must not divide by zero; it shows "Using saved instructions".
3. A cache file saved for different instructions or tools must never be restored (hash key).
4. If llama-server refuses to save a slot (e.g. "incomplete context checkpoints" on sliding-window models), the chat still succeeds; caching is just skipped for that model until restart.
5. Old chats saved before this change (no `context` field) must still load and continue.

---

### Task 1: Prompt split into stable instructions and per-chat context

**Files:**
- Create: `xyro/prompt.py` (move `system_prompt` here from `xyro/agent.py`)
- Modify: `xyro/agent.py` (import from prompt; build messages with the context note)
- Test: `tests/test_prompt.py`

**Interfaces:**
- Produces: `stable_prompt(cfg: Config, model_id: str, plan_mode: bool) -> str` — identity, rules, skills list, media/vision lines, planning section. No date, no memory.
- Produces: `chat_context(cfg: Config) -> str` — `"Today is <Weekday DD Month YYYY>. OS: <platform>.\n\n# Long-term memory (facts you saved earlier)\n<memory.md or (empty)>"`.
- Produces: `build_messages(cfg, model_id, session) -> list[dict]` — `[system: stable_prompt] + session["messages"]`, with `session["context"]` (set once, on the first message of the chat, via `chat_context`) prefixed to the first user message's text (string content, or the first text part of list content). Does not mutate `session["messages"]`.

- [ ] **Step 1: Write failing tests** in `tests/test_prompt.py`:
  - `test_stable_prompt_has_no_date_or_memory`: write `memory.md` containing `"likes Luau"` in a tmp workspace; assert `"likes Luau" not in stable_prompt(...)` and today's year not in it.
  - `test_stable_prompt_is_identical_across_calls_and_days`: two calls equal.
  - `test_context_rides_on_first_user_message_only`: session with messages `[user "hi", assistant "yo", user "again"]` and `context="CTX"`; `build_messages` → `[0]` is system, `[1]["content"].startswith("CTX")`, `[3]["content"] == "again"`, and `session["messages"][0]["content"] == "hi"` (unchanged).
  - `test_context_with_image_content`: first user content is a list `[text "look", image_url]` → the text part starts with `"CTX"` and the image part is kept.
  - `test_old_session_without_context_still_builds`: no `context` key → messages build, first user message unchanged.
- [ ] **Step 2: Run** `.venv\Scripts\python -m pytest -q tests/test_prompt.py` → FAIL (module missing).
- [ ] **Step 3: Implement** `xyro/prompt.py`; in `Agent.run`, set `session.setdefault("context", chat_context(self.cfg))` before the loop and replace the inline messages build with `build_messages`.
- [ ] **Step 4: Run** the full suite → all PASS.
- [ ] **Step 5: Commit** `git commit -m "Split instructions into a stable part and a per-chat context note"`

### Task 2: Progress helpers (load events, prompt reading, heartbeat)

**Files:**
- Create: `xyro/progress.py`
- Test: `tests/test_progress.py`

**Interfaces:**
- Produces: `parse_load_event(line: str) -> dict | None` — takes one SSE line from llama-server `/models/sse`. Payload shape: `{"model":…, "event":"status_change", "data":{"status":"loading","progress":{"stages":[…],"current":"text_model","value":0.42}}}` (confirm against a live server in Task 3 and adjust the parser if the payload is wrapped). Returns `{"stage": str, "fraction": float}` for loading progress, `{"loaded": True}` for `status == "loaded"`, else `None`.
- Produces: `reading_event(p: dict) -> dict` — `p` is llama-server's `prompt_progress` (`total`, `cache`, `processed`, `time_ms`). Returns `{"type": "reading", "processed": int, "total": int, "cached": int, "eta_s": float | None}`; `eta_s = (total - processed) * time_ms / 1000 / (processed - cache)` when `processed > cache`, else `None`.
- Produces: `async def with_heartbeats(queue: asyncio.Queue, interval: float) -> AsyncIterator[dict]` — yields queue items until it gets `None`; yields `{"type": "heartbeat", "elapsed": seconds_since_start}` whenever `interval` seconds pass without an item.

- [ ] **Step 1: Write failing tests**:
  - `test_parse_load_progress`, `test_parse_loaded`, `test_parse_ignores_other_lines` (`": ping"`, `""`, a non-JSON line).
  - `test_reading_eta`: `{"total":3400,"cache":0,"processed":1700,"time_ms":10000}` → `eta_s == 10.0`.
  - `test_reading_fully_cached_has_no_eta`: `{"total":3400,"cache":3400,"processed":3400,"time_ms":5}` → `eta_s is None` (Review Focus 2).
  - `test_heartbeat_fills_silence`: a queue fed `"a"`, then after 0.25 s `"b"`, then `None`, with `interval=0.1` → output contains `"a"`, at least one heartbeat, `"b"`, and ends.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `xyro/progress.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Progress helpers: load events, prompt reading ETA, heartbeats"`

### Task 3: Live progress end to end (manager, agent, server, page)

**Files:**
- Modify: `xyro/models.py` (`_start` reads `/models/sse` while loading; new `progress` property)
- Modify: `xyro/agent.py` (yield load progress; `return_progress`, `timings_per_token`)
- Modify: `xyro/server.py` (`stream()` uses `with_heartbeats(queue, 3.0)`)
- Modify: `web/app.js`, `web/style.css` (render progress)
- Test: `tests/test_models.py`

**Interfaces:**
- Consumes: Task 2 functions.
- Produces: `ModelManager.progress -> dict` — `{"model": id, "state": "loading"|"ready"|…, "stage": str, "fraction": float, "elapsed": float}`.
- Produces events to the page: `{"type":"loading","model":display,"fraction":f,"stage":s,"elapsed":t}`, `{"type":"reading",…}` (Task 2), `{"type":"speed","tps":x}` (throttled to one per second), `{"type":"heartbeat","elapsed":t}`.

- [ ] **Step 1: Write failing test** `test_load_failure_is_reported_not_stuck` (Review Focus 1): point a `ModelSpec` at a tmp file containing `b"not a gguf"`, call `ensure` on a manager with a short health timeout (add a `load_timeout` keyword to `ModelManager.__init__`, default `None` = current behaviour) → raises `ModelError` within the timeout and `progress["state"] == "error"`.
- [ ] **Step 2: Run** → FAIL (no `progress`).
- [ ] **Step 3: Implement.** In `_start`, run a background task that streams `GET /models/sse` (retry until the port answers) and stores `parse_load_event` results in `self._progress`; cancel it when ready or on failure. In `Agent.run`, start `ensure` as a task and, until it's done, yield a `loading` event every second from `models.progress`. Add `"return_progress": True, "timings_per_token": True` to the request body; turn `chunk["prompt_progress"]` into `reading_event(...)`. In the page, keep one progress line on the waiting reply: `Loading Xyro Ultra… 63 % · 2:10`, `Reading your message 42 % · 1,430 / 3,400 tokens · about 1 min left` (or `Using saved instructions` when `processed == cached`), `Writing · 7.3 tokens/s`; heartbeats update the elapsed time on whichever line is showing.
- [ ] **Step 4: Run** the full suite → PASS. Then with the site running, send a chat to Xyro Mini with the model unloaded and confirm in the browser (or with the `chat_test.py` scratch script) that loading, reading and speed events arrive, and that the `/models/sse` payload matches the parser (fix the parser and its test if it doesn't).
- [ ] **Step 5: Commit** `git commit -m "Live progress for loading, reading and writing, with heartbeats"`

### Task 4: Instructions read once (saved prompt cache)

**Files:**
- Modify: `xyro/models.py` (`args_for`: `-np 1`, `--slot-save-path`; new cache methods)
- Modify: `xyro/agent.py` (restore before the first request, save after the run)
- Test: `tests/test_models.py`

**Interfaces:**
- Consumes: `stable_prompt` (Task 1).
- Produces: `cache_key(model_id: str, stable: str, tools: list[dict]) -> str` — `f"{model_id}-{sha256(stable + json.dumps(tools, sort_keys=True)).hexdigest()[:16]}.bin"`.
- Produces: `async ModelManager.restore_prompt(key: str) -> bool` — if the file exists and this server process hasn't restored yet, `POST /slots/0?action=restore {"filename": key}`; returns whether it restored.
- Produces: `async ModelManager.save_prompt(key: str) -> None` — if the file doesn't exist and saving isn't disabled for this process, `POST /slots/0?action=save {"filename": key}`; on an error response, disable saving for this process and log it (Review Focus 4).

- [ ] **Step 1: Write failing tests**:
  - `test_cache_key_changes_with_instructions_or_tools` (Review Focus 3): changing one character of `stable`, or one tool, changes the key; the same inputs give the same key.
  - `test_args_have_one_slot_and_save_path`: `args_for` contains `-np 1` and `--slot-save-path <workspace>\.xyro\prompt-cache` (the folder is created).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**, calling `restore_prompt` after `ensure` and `save_prompt` after a run that ended without error. Plan mode uses a different tool list, so it gets its own key automatically.
- [ ] **Step 4: Run** the suite → PASS. Then live: on Xyro Mini, start a chat (cache saved), restart the site, start a new chat, and confirm the first `reading` event shows `cached` ≈ the instructions' token count and the reply starts faster. Repeat on Max. If a model refuses to save, confirm the chat still answers.
- [ ] **Step 5: Commit** `git commit -m "Save each model's read instructions to disk and reuse them"`

### Task 5: Busy model protection

**Files:**
- Modify: `xyro/server.py`, `web/app.js`
- Test: `tests/test_busy.py`

**Interfaces:**
- Produces: `busy_conflict(active: dict[str, str], sid: str, model_id: str) -> str | None` in `xyro/server.py` — `active` maps running session ids to model ids. Returns the other session's id when a different session is running on a different model, else `None`.
- Produces event: `{"type": "busy", "model": display, "session": other_sid, "title": other_title}`.

- [ ] **Step 1: Write failing tests**: `test_no_conflict_when_idle`, `test_no_conflict_same_model` (two chats on Mini may queue on the same server), `test_conflict_other_model_running` → returns the other sid.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**: `/api/chat` records the run in `ACTIVE` while its worker runs; on a conflict it streams the `busy` event and ends without touching the model. The page shows "Xyro Ultra is busy with “<title>”" with a **Stop that chat** button (`POST /api/stop/<sid>`).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Don't kill a running chat when another chat needs a different model"`

### Task 6: Ultra on E: and the fastest settings per model

**Files:**
- Modify: `config/xyro.toml`, `xyro/config.py` (`ModelSpec.ubatch: int | None = None`, `ModelSpec.threads: int = 8`), `xyro/models.py` (use them)
- Create: `scripts/bench_models.py`
- Modify: `docs/benchmarks.md`, `README.md`
- Test: `tests/test_models.py`

**Interfaces:**
- Produces: `args_for` uses `-t spec.threads`, and `-b/-ub spec.ubatch` when set (replacing the hard-coded 2048 for `moe-streamed`).
- Produces: `scripts/bench_models.py <model_id> [--placement P] [--ubatch N] [--threads N]` — starts llama-server via `ModelManager.args_for` with the overrides, records load seconds, then sends the real stable instructions plus "Write about 150 words about Roblox." with `cache_prompt: false`, and prints one Markdown table row: load s, prompt tok/s, generation tok/s.

- [ ] **Step 1: Write failing test** `test_ubatch_and_threads_from_config`: spec with `ubatch=4096, threads=16` → `-ub 4096`, `-b 4096`, `-t 16`; spec without `ubatch` and kind `moe` → no `-ub`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Ultra to E:** after the copy finishes, check all 7 shards and the mmproj by size against D:, set Ultra's `file`/`vision` to `E:\XyroModels\xyro-ultra\…`, and set `ubatch = 4096` so a 3.4k-token prompt is read in one pass.
- [ ] **Step 6: Sweep** (site stopped, one run at a time, nothing else using the GPU):
  - Mini: placement `experts-in-ram` vs `fit`; ubatch 512 vs 2048; threads 8 vs 16.
  - Xyro: ubatch 512 vs 2048; threads 8 vs 16.
  - Max: `experts-in-ram` vs `fit`; ubatch 2048 vs 4096.
  - Ultra (E:): ubatch 2048 vs 4096; threads 8 vs 16.

  Keep the setting that wins on generation speed unless it costs more than 10 % prompt speed; write all rows into `docs/benchmarks.md` and the winners into `config/xyro.toml`.
- [ ] **Step 7: Verify** with the site: a two-message chat on each model (Ultra too) shows progress, answers correctly, and the second message reuses the cache. Record Ultra's real numbers; update the README speed table and the hint text in `web/app.js` (`updateHint`) to the measured Ultra speed.
- [ ] **Step 8: Commit** `git commit -m "Ultra on the E: NVMe; measured-fastest settings for every model"`. Don't delete the D: copy; ask the user.
