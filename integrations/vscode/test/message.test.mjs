import { test } from "node:test";
import assert from "node:assert/strict";
import { askMessage, selectionLines } from "../out/message.js";

test("a selection becomes a fenced block with its path and lines", () => {
  const m = askMessage({ path: "src/a.ts", languageId: "typescript", text: "let x = 1;\nlet y = 2;", startLine: 3, endLine: 4 });
  assert.equal(m, "In `src/a.ts` (lines 3-4):\n```typescript\nlet x = 1;\nlet y = 2;\n```\n\n");
});

test("one line says line, not lines", () => {
  const m = askMessage({ path: "a.lua", languageId: "lua", text: "print(1)", startLine: 7, endLine: 7 });
  assert.ok(m.startsWith("In `a.lua` (line 7):\n```lua\n"));
});

test("no selection: just the file", () => {
  assert.equal(askMessage({ path: "src/a.ts" }), "About the file `src/a.ts`: ");
  assert.equal(askMessage({ path: "src/a.ts", text: "   \n" }), "About the file `src/a.ts`: ");
});

test("code that holds ``` gets a longer fence", () => {
  const m = askMessage({ path: "README.md", languageId: "markdown", text: "```js\nx\n```", startLine: 1, endLine: 3 });
  assert.ok(m.includes("````markdown\n```js\nx\n```\n````"));
});

test("plain text has no language on the fence", () => {
  const m = askMessage({ path: "notes.txt", languageId: "plaintext", text: "hi", startLine: 1, endLine: 1 });
  assert.ok(m.includes("```\nhi\n```"));
});

test("selection lines are 1-based and skip a last line selected only up to its start", () => {
  assert.deepEqual(selectionLines({ line: 2, character: 0 }, { line: 5, character: 0 }), { startLine: 3, endLine: 5 });
  assert.deepEqual(selectionLines({ line: 2, character: 4 }, { line: 5, character: 3 }), { startLine: 3, endLine: 6 });
  assert.deepEqual(selectionLines({ line: 2, character: 0 }, { line: 2, character: 0 }), { startLine: 3, endLine: 3 });
});
