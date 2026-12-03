// Run: npm test  (builds, then node --test test/)
import { test } from "node:test";
import assert from "node:assert/strict";
import { SseParser } from "../out/sse.js";

test("whole events in one chunk", () => {
  const p = new SseParser();
  const evs = p.feed('data: {"type":"text","text":"Hi"}\n\ndata: {"type":"done"}\n\n');
  assert.deepEqual(evs, [{ type: "text", text: "Hi" }, { type: "done" }]);
});

test("events split across chunks, even mid-line", () => {
  const p = new SseParser();
  assert.deepEqual(p.feed('data: {"type":"te'), []);
  assert.deepEqual(p.feed('xt","text":"a"}\n'), []);
  assert.deepEqual(p.feed('\ndata: {"type":"done"}\n\n'), [{ type: "text", text: "a" }, { type: "done" }]);
});

test("CRLF line ends and data: without a space", () => {
  const p = new SseParser();
  assert.deepEqual(p.feed('data:{"type":"done"}\r\n\r\n'), [{ type: "done" }]);
});

test("comments, [DONE], bad JSON and non-objects are skipped", () => {
  const p = new SseParser();
  const evs = p.feed(': ping\n\ndata: [DONE]\n\ndata: {oops\n\ndata: 42\n\ndata: {"type":"done"}\n\n');
  assert.deepEqual(evs, [{ type: "done" }]);
});

test("an event with no type is skipped", () => {
  const p = new SseParser();
  assert.deepEqual(p.feed('data: {"text":"x"}\n\n'), []);
});

test("end() flushes a last event without a blank line", () => {
  const p = new SseParser();
  assert.deepEqual(p.feed('data: {"type":"done"}'), []);
  assert.deepEqual(p.end(), [{ type: "done" }]);
});

test("text with unicode survives", () => {
  const p = new SseParser();
  assert.deepEqual(p.feed('data: {"type":"text","text":"héllo ✓"}\n\n'), [{ type: "text", text: "héllo ✓" }]);
});
