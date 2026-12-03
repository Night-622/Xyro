import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import os from "node:os";
import { initialState, reduce, readingText, fmtTime, changedSince, viewItem } from "../out/reducer.js";

const run = (...evs) => evs.reduce((s, e) => reduce(s, e), initialState());
const kinds = (s) => s.items.map((i) => i.kind);

test("sending adds your message and the model's name, and makes it busy", () => {
  const s = run({ type: "x_user", text: "hi", model: "Vesper" });
  assert.deepEqual(kinds(s), ["user", "who"]);
  assert.equal(s.items[0].text, "hi");
  assert.equal(s.items[1].name, "Vesper");
  assert.equal(s.busy, true);
});

test("session remembers the chat id and the reply's turn", () => {
  const s = run({ type: "session", id: "api-abc", title: "t", turn: 2 });
  assert.equal(s.sessionId, "api-abc");
  assert.equal(s.turn, 2);
});

test("text pieces join into one block until a turn ends", () => {
  const s = run({ type: "text", text: "Hel" }, { type: "text", text: "lo" }, { type: "turn_end" }, { type: "text", text: "Again" });
  assert.deepEqual(kinds(s), ["text", "text"]);
  assert.equal(s.items[0].text, "Hello");
  assert.equal(s.items[1].text, "Again");
});

test("thinking is its own block, and text after it starts a new one", () => {
  const s = run({ type: "thinking", text: "hmm " }, { type: "thinking", text: "ok" }, { type: "text", text: "Hi" });
  assert.deepEqual(kinds(s), ["thinking", "text"]);
  assert.equal(s.items[0].text, "hmm ok");
});

test("a tool card runs, then shows ok or failed with its output", () => {
  let s = run({ type: "tool_start", id: "c1", name: "read_file", args: { path: "a.lua" } });
  const t = s.items[0];
  assert.equal(t.kind, "tool");
  assert.equal(t.summary, "a.lua");
  assert.equal(t.status, "running");
  assert.equal(s.progress, "Running read_file");
  s = reduce(s, { type: "tool_end", id: "c1", name: "read_file", ok: true, text: "contents", files: [] });
  assert.equal(s.items[0].status, "ok");
  assert.equal(s.items[0].output, "contents");
  assert.equal(s.progress, "");
  s = reduce(s, { type: "tool_start", id: "c2", name: "run_command", args: { command: "dir" } });
  s = reduce(s, { type: "tool_end", id: "c2", name: "run_command", ok: false, text: "nope" });
  assert.equal(s.items[1].status, "failed");
});

test("text after a tool starts a new block", () => {
  const s = run({ type: "text", text: "a" }, { type: "tool_start", id: "c1", name: "x", args: {} }, { type: "text", text: "b" });
  assert.deepEqual(kinds(s), ["text", "tool", "text"]);
});

test("the feel tool is hidden: its mood line shows instead", () => {
  const s = run({ type: "tool_start", id: "f", name: "feel", args: {} },
    { type: "mood", model: "Vesper", mood: "delighted", why: "it worked" },
    { type: "tool_end", id: "f", name: "feel", ok: true, text: "" });
  assert.deepEqual(kinds(s), ["mood"]);
  assert.equal(s.items[0].text, "💭 Vesper feels delighted (it worked)");
});

test("a diff is offered for files in the open folder, once the tool worked", () => {
  const project = path.join(os.tmpdir(), "proj");
  let s = initialState(project);
  for (const e of [{ type: "session", id: "api-a", turn: 4 },
                   { type: "tool_start", id: "w", name: "write_file", args: { path: "a.lua" } }]) s = reduce(s, e);
  const t = s.items[0];
  assert.equal(t.diffPath, path.join(project, "a.lua"));
  assert.equal(t.diffTurn, 4);
  assert.equal(t.diffSession, "api-a");
  assert.equal(t.canDiff, false);
  s = reduce(s, { type: "tool_end", id: "w", name: "write_file", ok: true, text: "Wrote" });
  assert.equal(s.items[0].canDiff, true);
  const failed = [{ type: "tool_start", id: "w", name: "write_file", args: { path: "a.lua" } },
    { type: "tool_end", id: "w", name: "write_file", ok: false, text: "declined" }].reduce(reduce, initialState(project));
  assert.equal(failed.items[0].canDiff, false);
  const outside = reduce(initialState(project), { type: "tool_start", id: "w", name: "write_file", args: { path: path.join(os.tmpdir(), "elsewhere", "a.lua") } });
  assert.equal(outside.items[0].diffPath, null);
  const reading = reduce(initialState(project), { type: "tool_start", id: "r", name: "read_file", args: { path: "a.lua" } });
  assert.equal(reading.items[0].diffPath, null);
});

test("approvals: waiting, then answered; only some kinds can be approved here", () => {
  let s = run({ type: "approval", id: "a1", title: "Run a command", detail: "dir", kind: "command" },
    { type: "approval", id: "a2", title: "Delete file", detail: "x", kind: "delete" });
  assert.equal(s.items[0].state, "waiting");
  assert.equal(s.items[0].siteOnly, false);
  assert.equal(s.items[1].siteOnly, true);
  s = reduce(s, { type: "x_approval_sending", id: "a1" });
  assert.equal(s.items[0].state, "sending");
  s = reduce(s, { type: "approval_done", id: "a1", approved: true });
  s = reduce(s, { type: "approval_done", id: "a2", approved: false });
  assert.equal(s.items[0].state, "approved");
  assert.equal(s.items[1].state, "denied");
});

test("a key's automatic yes or no is shown", () => {
  const s = run({ type: "approval_auto", title: "Write outside Xyro Files", kind: "write", approved: false });
  assert.equal(s.items[0].kind, "auto");
  assert.equal(s.items[0].approved, false);
});

test("questions show what you answered", () => {
  let s = run({ type: "question", id: "q", question: "Colour?", options: [{ label: "Red" }], multi: false });
  assert.equal(s.items[0].answered, null);
  s = reduce(s, { type: "question_done", id: "q", answers: ["Red"], other: "and blue" });
  assert.equal(s.items[0].answered, "Red · and blue");
  s = reduce(run({ type: "question", id: "q", question: "?", options: [], multi: false }), { type: "question_done", id: "q", answers: [], other: "" });
  assert.equal(s.items[0].answered, "(nothing)");
});

test("progress line: loading, reading, writing speed, heartbeat time", () => {
  let s = run({ type: "loading", model: "Vesper", fraction: 0.42, elapsed: 3 });
  assert.equal(s.progress, "Loading Vesper… 42% · 3s");
  s = reduce(s, { type: "reading", processed: 500, total: 1000, cached: 0, eta_s: 12 });
  assert.equal(s.progress, "Reading your message 50% · 500 / 1,000 tokens · about 12 s left");
  s = reduce(s, { type: "speed", tps: 23.5 });
  assert.equal(s.progress, "Writing · 23.5 tokens/s");
  assert.equal(s.speed, 23.5);
  s = reduce(s, { type: "heartbeat", elapsed: 75 });
  assert.equal(s.progress, "Writing · 23.5 tokens/s · 1:15");
});

test("readingText and fmtTime match the site", () => {
  assert.equal(readingText({ processed: 1000, total: 1000, cached: 1000 }), "Using saved instructions");
  assert.equal(readingText({ processed: 200, total: 1000, cached: 100, eta_s: 150 }),
    "Reading your message 20% · 200 / 1,000 tokens (100 from saved instructions) · about 3 min left");
  assert.equal(fmtTime(59), "59s");
  assert.equal(fmtTime(61), "1:01");
});

test("busy, errors and done", () => {
  let s = run({ type: "x_user", text: "hi", model: "X" }, { type: "busy", model: "Vesper", session: "s2", title: "Other chat" });
  assert.equal(s.items.at(-1).kind, "busy");
  s = reduce(s, { type: "error", text: "boom" });
  assert.equal(s.items.at(-1).kind, "error");
  s = reduce(s, { type: "done" });
  assert.equal(s.busy, false);
  assert.equal(s.progress, "");
});

test("a connection problem ends the run with a message", () => {
  const s = run({ type: "x_user", text: "hi", model: "X" }, { type: "x_error", text: "Can't reach Xyro" });
  assert.equal(s.busy, false);
  assert.equal(s.items.at(-1).text, "Can't reach Xyro");
});

test("checkpoints offer undo, then show the result", () => {
  let s = run({ type: "checkpoint", turn: 3, files: ["C:/p/a.lua", "C:/p/b.lua"] });
  assert.equal(s.items[0].kind, "checkpoint");
  assert.equal(s.items[0].state, "ready");
  s = reduce(s, { type: "x_undo_working", turn: 3 });
  assert.equal(s.items[0].state, "working");
  s = reduce(s, { type: "x_undo_failed", turn: 3, text: "busy" });
  assert.equal(s.items[0].state, "failed");
  assert.equal(s.items[0].error, "busy");
  s = reduce(s, { type: "x_undone", turn: 3, restored: ["C:/p/a.lua"] });
  assert.equal(s.items[0].state, "undone");
});

test("todos are kept for the list at the top", () => {
  const s = run({ type: "todos", todos: [{ content: "a", status: "completed" }, { content: "b", status: "in_progress" }] });
  assert.equal(s.todos.length, 2);
});

test("helper (subagent) events gather into one card", () => {
  const s = run({ type: "helper", event: { type: "start", agent: "explore", model: "Nano", task: "find the shop", read_only: true } },
    { type: "helper", event: { type: "tool_start", name: "search_files", args: { pattern: "Shop" } } },
    { type: "helper", event: { type: "text", text: "Found it" } });
  assert.deepEqual(kinds(s), ["helper"]);
  assert.equal(s.items[0].title, "🧑‍🔧 explore agent on Nano (look only): find the shop");
  assert.deepEqual(s.items[0].log, ["• search_files Shop"]);
  assert.equal(s.items[0].text, "Found it");
});

test("unknown events change nothing", () => {
  const s = run({ type: "something_new" });
  assert.equal(s.items.length, 0);
});

test("changedSince lists the items changed after a revision", () => {
  let s = run({ type: "text", text: "a" }, { type: "tool_start", id: "c", name: "x", args: {} });
  const mark = s.rev;
  s = reduce(s, { type: "tool_end", id: "c", name: "x", ok: true, text: "" });
  assert.deepEqual(changedSince(s, mark).map((c) => c.index), [1]);
  assert.deepEqual(changedSince(s, 0).map((c) => c.index), [0, 1]);
});

test("viewItem renders text as safe HTML", () => {
  const s = run({ type: "text", text: "**hi** <b>x</b>" });
  const v = viewItem(s.items[0]);
  assert.equal(v.html, "<p><strong>hi</strong> &lt;b&gt;x&lt;/b&gt;</p>");
});

test("viewItem renders notes as safe HTML too", () => {
  const s = run({ type: "x_note", text: "Run **Xyro: Set API key** <i>" });
  assert.equal(viewItem(s.items[0]).html, "<p>Run <strong>Xyro: Set API key</strong> &lt;i&gt;</p>");
});
