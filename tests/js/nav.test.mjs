// Run: node --test "tests/js/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { groupChats, fuzzyScore, matchShortcut } from "../../web/nav.js";

const now = new Date(2026, 11, 3, 0, 30);           // 00:30 on 3 Dec: "yesterday" was an hour ago
const at = (d) => d.getTime() / 1000;

test("chats are grouped by date, pinned first, empty groups dropped", () => {
  const list = [
    { id: "a", title: "today", updated: at(new Date(2026, 11, 3, 0, 10)) },
    { id: "b", title: "yesterday 23:50", updated: at(new Date(2026, 11, 2, 23, 50)) },
    { id: "c", title: "old", updated: at(new Date(2026, 9, 1)) },
    { id: "d", title: "pinned old", updated: at(new Date(2026, 0, 1)), pinned: true },
    { id: "e", title: "five days", updated: at(new Date(2026, 10, 28)) },
  ];
  const g = groupChats(list, now);
  assert.deepEqual(g.map((x) => x.label), ["Pinned", "Today", "Yesterday", "Last 7 days", "Older"]);
  assert.deepEqual(g.map((x) => x.chats.map((c) => c.id)), [["d"], ["a"], ["b"], ["e"], ["c"]]);
  assert.deepEqual(groupChats([], now), []);
});

test("old chats without pinned/updated still group", () => {
  const g = groupChats([{ id: "x", title: "no fields" }], now);
  assert.equal(g.length, 1);
  assert.equal(g[0].chats[0].id, "x");
});

test("fuzzy score: in-order letters match, substrings beat scattered, others are 0", () => {
  assert.equal(fuzzyScore("xyz", "Xyro Max"), 0);
  assert.ok(fuzzyScore("max", "Switch to Xyro Max") > 0);
  assert.ok(fuzzyScore("max", "Xyro Max") > fuzzyScore("max", "make a box"));
  assert.ok(fuzzyScore("nc", "New chat") > fuzzyScore("nc", "Open Xyro Files and check"));
  assert.ok(fuzzyScore("", "anything") > 0);
});

const key = (k, mods = {}) => ({ key: k, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, ...mods });

test("shortcuts", () => {
  assert.equal(matchShortcut(key("k", { ctrlKey: true }), false), "palette");
  assert.equal(matchShortcut(key("K", { ctrlKey: true }), true), "palette");
  assert.equal(matchShortcut(key("b", { ctrlKey: true }), true), "sidebar");
  assert.equal(matchShortcut(key("Escape"), true), "close");
  assert.equal(matchShortcut(key("n", { altKey: true }), false), "new");
  assert.equal(matchShortcut(key("ArrowUp", { altKey: true }), false), "prev");
  assert.equal(matchShortcut(key("ArrowDown", { altKey: true }), false), "next");
  assert.equal(matchShortcut(key("/"), false), "focus");
  assert.equal(matchShortcut(key("?", { shiftKey: true }), false), "help");
});

test("while typing, only palette, sidebar and close work", () => {
  assert.equal(matchShortcut(key("/"), true), null);
  assert.equal(matchShortcut(key("n", { altKey: true }), true), null);
  assert.equal(matchShortcut(key("?", { shiftKey: true }), true), null);
  assert.equal(matchShortcut(key("n", { ctrlKey: true }), false), null);   // never take the browser's Ctrl+N
});
