# Decisions and deferred issues: 2026-12-03 build

Everything the builder decided on the owner's behalf (rulings, with what each costs if wrong), and every minor review finding deliberately left for later, from the four plans built on branch `speed-and-progress`.

## speed-and-progress

### Rulings
- Setup: Ruling: work on branch speed-and-progress in the main checkout, not a worktree — the CUDA builds, both venvs and the live site live in this folder and are git-ignored, so a worktree couldn't run or verify anything — cost if wrong: main checkout is on a branch while work is in progress.
- Task 3: Ruling: added speed_event() (not in the plan) — the live run showed "0.0 tokens/s" after the first token; the helper waits for 2+ tokens and a real rate — cost if wrong: first speed shows one update later.
- Task 3: Ruling: tool runs and media progress also drive the progress line ("Running <tool>") — otherwise heartbeats would keep showing a stale "Writing" line during tools — cost if wrong: none.
- Task 5: Ruling: /api/model/{id} (manual model switch) also refuses with 409 while another model has a running chat — same failure mode as a chat — cost if wrong: none.
- Task 6: Ruling: the existing fit test now sets ubatch=2048 itself — the hard-coded 2048 for streamed models moved to config (Max, Ultra), as the plan says — cost if wrong: none.
- Task 6: Ultra copied to E: (all 8 files byte-size identical to D:), config points there with ubatch 4096 / threads 16. Measured: load 75 s, prompt 4210 tokens in 768 s, writing 0.089 tok/s (11.2 s/token, measured over 90 s). Ruling: stopped the remaining two Ultra variants (each ~1 h) — RAM (0.1 GB free; 21 GiB dense re-read per token) dominates, not batch/threads — cost if wrong: a slightly better Ultra setting stays untested.

### Review fixes

### Deferred minors

## claude-parity

### Rulings
- Setup: Ruling: same branch (speed-and-progress) and main checkout as the speed plan — this plan builds on its prompt/progress code and needs the live site — cost if wrong: one branch carries two plans.
- Task 2: Ruling: background jobs use Popen + a reader thread, not asyncio subprocesses — jobs must outlive one tool call/event loop — cost if wrong: none.
- Task 3: Ruling: undo also tells the model (a user note listing restored files) and refuses while the chat is running — otherwise the model would believe its edits still exist — cost if wrong: one extra message in history.
- Task 4: Ruling: Claude skills are read only from ~/.claude/skills/<name>/SKILL.md (the standard personal-skill layout), not its synced/ or .trash/ subfolders — those hold claude.ai skills that rely on Claude-only tools (computer use, Chrome) and would bloat every prompt — cost if wrong: The owner copies a skill to the top level to use it.
- Task 5: Ruling: compact() takes the server URL and context size instead of the agent object; the old part is sent as a plain transcript (not chat turns) — avoids template errors from orphaned tool messages and keeps the module testable — cost if wrong: none. Live check deferred to the end-of-plan pass.
- Task 6: Ruling: JS test command is node --test "tests/js/*.test.mjs" — Node 24 treats a bare folder argument as one file — cost if wrong: none.
- Task 7: Ruling: read-only helpers get only read_only tools via a filter in Agent.run (not plan mode) — plan mode would add 'call submit_plan' instructions a helper can't follow — cost if wrong: none. Note: a helper run replaces the model's cached context, so the main chat re-reads its history afterwards. Live check deferred to the end-of-plan pass.
- Task 8: Ruling: headless Edge runs with its own profile folder (.xyro/edge-profile) and accepts plain C:\ paths and bare domains too — an open Edge window would otherwise block it — cost if wrong: none. Sample render checked by eye.
- Task 9: Ruling: MCPHub.load takes the log path as an argument (the plan had it implicit) and the agent now looks tools up in the per-request tool list instead of ALL_TOOLS, so MCP tools are callable and plan-mode filtering still applies — cost if wrong: none.
- Task 10: Ruling: propose_change lives in tools/system.py and imports selfedit lazily — importing selfedit first caused a circular import — cost if wrong: none. Ruling: protection covers several marked blocks (approve() and the /api/approval endpoint), and self_edit is never auto-allowed. Ruling: self-edits read/write exact bytes and match old_text across CRLF/LF — git autocrlf may leave CRLF files. Live check in the end-of-plan pass.
- Final: fixed I6 (compaction looped on 8K models: re-summarised the summary every step) — split_for_compaction now cuts by size at any non-tool message and refuses when old is only a summary — test_cut_inside_one_long_turn, test_no_recompaction_of_a_lone_summary RED→GREEN. Ruling: my first lone-summary test expected no compaction where compaction was legitimate progress; corrected to the looping case.

### Review fixes
- C1 (case/dot/~ variants reach protected files) — test_refuses_case_dot_and_shortname_variants, test_case_variant_propose_leaves_protected_file_alone RED→GREEN
- I1 (failed commit/crash leaves change; dirty files swept into commit) — test_failed_commit_restores_everything, test_refuses_files_with_uncommitted_edits RED→GREEN
- I2 (diff cut at 60k but whole change applied) — test_refuses_diffs_too_long_to_show RED→GREEN
- I3 (file tools could edit Xyro's own code after one "always allow", or freely via /project) — Xyro's folder and workspace/.xyro raise Refused in allow_write/move/delete — test_file_tools_cannot_change_xyro_itself, test_file_tools_cannot_touch_private_data RED→GREEN (test adjusted to reach the guard with replace_all: README has many "Xyro").
- I4 (Undo trusted a model-writable manifest) — .xyro is off-limits (I3) and restore only touches paths recorded in the chat — test_restore_only_touches_recorded_paths RED→GREEN. Also: undo of a turn with nothing to restore no longer adds a note.
- I5 (checkpoints could copy huge files, recurse into the store, block the event loop, never pruned) — test_big_files_are_noted_not_copied, test_folder_holding_the_store_is_never_copied, test_make_folder_on_existing_folder_saves_nothing, test_prune_removes_old_checkpoints RED→GREEN
- I6 (compaction looped on 8K models: re-summarised the summary every step) — split_for_compaction now cuts by size at any non-tool message and refuses when old is only a summary — test_cut_inside_one_long_turn, test_no_recompaction_of_a_lone_summary RED→GREEN. Ruling: my first lone-summary test expected no compaction where compaction was legitimate progress; corrected to the looping case.
- I7 (malformed mcp.json stopped the site) — type checks, HTTP servers explained, list_tools under a timeout, lifespan guarded, tests load the real config — test_malformed_config_is_logged_not_raised, test_http_servers_are_explained RED→GREEN, test_real_config_file_loads added.
- I8 (speed plan Task 6 unfinished) — Ultra moved and measured, docs and config committed.

### Deferred minors
- Stop doesn't skip later tool calls in the same batch (a later ask_user/propose_change can still open a card).
- /api/stop resolves approvals and questions of every chat, not just that one.
- ACTIVE[sid] is set inside the worker, after the busy check (small race); two runs on one session clear each other's entry.
- prompt-cache key ignores the GGUF file/size/-c; cache files (320–580 MB each) are never pruned.
- the chat context date is fixed at chat start, so a chat resumed days later sees the old date.
- Job.take_new can drop a line appended between slice and len().
- /api/restart uses os._exit, leaving MCP servers and background jobs running.
- MCP servers start one after another (a hung server delays startup up to 120 s); the MCP card shows only 3,000 characters of arguments.
- an unknown slash command clears the typed text (pasting "/usr/..." loses it).
- undoing an older turn silently discards later turns' changes to the same files; the later turn's Undo button stays enabled.
- tests missing for slot-save refusal, /api/stop resolving questions, npx -> .cmd resolution.
- protecting the approval blocks' text isn't protecting behaviour (a self-edit could add an override elsewhere); every self-edit diff is still approved by the owner, so this is defence in depth.
- a failed self-edit that created a Python package can leave a __pycache__ folder (gitignored, harmless).

## api-keys

### Rulings
- Setup: Ruling: same branch and checkout as the other two plans (needs the live site) — cost if wrong: one branch carries three plans.
- Task 2: Ruling: refactor task — runner tests written with the move, not before; test_bad_chat_ids_are_refused and test_model_is_claimed_before_the_run_starts cover behaviour the old code lacked (chat ids were used as file names unchecked — a path-traversal risk once API keys exist; ACTIVE was set after the busy check, the review's minor race) — cost if wrong: none. start_chat takes no policy yet; Task 3 adds the key. Live site check deferred until the Ultra benchmark frees the GPU.
- Task 3: Ruling: the key's policy is re-read (key_lookup) at every approval, so revoking or tightening a key takes effect mid-run (Review Focus 1); API questions also time out to 'no answer'; OpenAI-style runs can turn questions off (questions=False) — cost if wrong: none.
- Task 4+5: Ruling: implemented together in xyro/api.py (one router, shared auth and session helpers), one commit — cost if wrong: a reviewer sees two tasks in one diff.
- Task 4: Ruling: API chats are owned by their key (key_id on the session); another key gets 403; ids are prefixed api- (OpenAI-style runs api-oa-) — Review Focus 5.
- Task 4: Ruling: native callers can approve only TRUSTED_KINDS; deletes, self-edits and plans are site-only (spec anti-goal) — 403 otherwise.
- Task 5: Ruling: usage.completion_tokens is an estimate (chars/4) and prompt from the session's last ctx_used — the agent may run several model calls per reply — cost if wrong: approximate token counts.
- Task 5: Ruling: passthrough marks the model busy (runner.active) for its duration, so a site chat can't switch models under it — Review Focus 2.
- Task 6: Ruling: /file now needs the site token (?t= since img/video tags can't send headers) and refuses workspace/.xyro; /api/files needs the token; the old startswith check ("Xyro Files2") replaced by a real containment check — carried ruling from the parity review — test_file_endpoints_need_the_site_token RED→GREEN.

### Review fixes
- C1 (any key, even deny, could make writes anywhere free via `project`) — API projects are marked project_by=api; in_workspace only treats site-set projects as free — test_api_project_does_not_make_writes_free, test_native_api_marks_its_project RED→GREEN (test_site_project_still_free guards the site behaviour).
- I2 (same chat could run twice, breaking the busy rule) — start_chat refuses a chat that is running — test_same_chat_cannot_start_twice RED→GREEN.
- I3 (revoke didn't stop running chats; docs said it did) — revoke stops that key's chats; lowering a policy to deny refuses its waiting approvals — test_revoke_stops_that_keys_chats RED→GREEN.
- I4 (OpenAI runs kept going after the client left; no way to stop them) — streaming stops on hang-up, non-stream polls is_disconnected, x-xyro-session header — test_openai_stream_closed_early_stops_the_run, test_openai_response_names_its_chat RED→GREEN.
- I5 (chat reads had no auth; GET reset stop; tools could read other chats/keys) — token on /api/sessions and /api/session/{id}; stop only reset by start_chat; tools can't read .xyro except memory.md (read, search, glob, list, copy, zip) — test_chat_reads_need_the_site_token, test_reading_a_session_does_not_cancel_a_stop, test_tools_cannot_read_private_data RED→GREEN.
- I6 (DNS rebinding could mint a lasting key) — TrustedHostMiddleware for 127.0.0.1/localhost — test_foreign_host_header_is_refused RED→GREEN; site test clients now use base_url 127.0.0.1.
- I7 (every OpenAI call made a new chat; key name never shown) — one chat per conversation (hash of key, system text, first user message); /api/sessions returns key_name and the badge shows it — test_openai_conversation_reuses_its_chat, test_sessions_list_shows_key_name RED→GREEN.

### Deferred minors
- `tools: []` runs the full agent, not passthrough; Cline's XML-tool mode (no `tools`) would get the full agent — needs a real-client check.
- malformed request bodies return plain 500 instead of OpenAI-shaped 400.
- under `deny`, the model is told "the user declined" rather than "this app's key refuses approvals".
- passthrough relays llama-server error statuses as 200; a cancelled passthrough can leak its busy claim.
- the OpenAI stream sends nothing while loading or waiting for an approval (clients may time out); add keep-alives.
- the native approval gate, KeyStore.verify and the /api/keys checks aren't inside protected blocks; consider protecting xyro/apikeys.py.
- KeyStore.verify rewrites api-keys.json on every request (can fail on Windows file locks; a corrupt file reads as empty and the next create wipes it).
- /file serves html/svg inline from the site's origin (add CSP sandbox/nosniff or force download).
- the site token appears in /file?t= URLs (access logs, history).
- start_chat can leak the model claim if attachment handling raises.
- docs/api.md says every busy case is 409; the native stream answers 200 with a busy event.

## navigation

### Rulings
- Task 2: Ruling: DELETE /api/session/{sid} now validates the id (it was used as a file name unchecked) — found while adding PATCH — cost if wrong: none.
- Final: Ruling: ui_check.mjs is a script (needs the running site), not part of pytest/node --test — cost if wrong: it must be run by hand after UI changes.

### Review fixes
- C1 (double-click rename never worked: the click's openChat re-rendered the list under the rename box) — 2nd click of a double-click no longer opens the chat; the list doesn't re-render while renaming — scripts/ui_check.mjs "double-click rename" RED→GREEN in real headless Edge (CDP mouse events).
- I2 (rename/pin moved old chats into Today) — PATCH restores the file's mtime — test_rename_and_pin_keep_the_chat_date RED→GREEN.
- I3 (narrow-screen sidebar overlay couldn't be closed with the mouse) — closes on picking a chat, new chat, or a click outside — ui_check "narrow sidebar closes after picking a chat" / "on a click outside it" RED→GREEN.
- I4 (listing/search parsed many files on the event loop) — plain def endpoints (threadpool) and search skips files whose raw text can't match — test_listing_and_search_run_off_the_event_loop RED→GREEN.

### Deferred minors
- PATCH on an unknown id creates a phantom chat; PATCH body types not checked (null title -> "None", "false" pins).
- rapid/held Alt+Up/Down steps from the not-yet-loaded chat; checkbox/select focus counts as typing; Ctrl+Shift+B/K are taken (shiftKey unchecked).
- "?" ignored while the message box is focused and adds a note to the transcript; Esc doesn't close the outline or clear search hits.
- palette accessibility (focus return, roles, Tab, scrollIntoView for the selected row); pin buttons invisible to keyboard focus.
- message search doesn't handle error/stale responses; palette model switch drops status badges until the next refresh.
- Open in Explorer goes through explorer.exe's command line (use os.startfile); DST off-by-an-hour in "Yesterday".
