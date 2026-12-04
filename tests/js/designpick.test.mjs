import { test } from "node:test";
import assert from "node:assert/strict";
import { withPicker, cleanPick, describePick, PICKER } from "../../web/designpick.js";

test("the picker goes in before </body>, or at the end", () => {
  assert.equal(withPicker("<html><body>x</body></html>"), "<html><body>x" + PICKER + "</body></html>");
  assert.equal(withPicker("<p>no body</p>"), "<p>no body</p>" + PICKER);
});

test("a frame's report is cleaned to short text and plain numbers", () => {
  const p = cleanPick({ xyroPick: { tag: "A", text: "  Sign\n up  ", path: "body > a.cta", x: 10.4, y: 20, w: 160, h: 44 } });
  assert.deepEqual(p, { tag: "a", text: "Sign up", path: "body > a.cta", x: 10, y: 20, w: 160, h: 44 });
  assert.equal(cleanPick({ xyroPick: { tag: "<img onerror=x>", text: "x" } }), null);
  assert.equal(cleanPick({ other: 1 }), null);
  assert.equal(cleanPick(null), null);
  const big = cleanPick({ xyroPick: { tag: "div", text: "y".repeat(5000), path: "z".repeat(5000), x: 1e9, y: "3", w: NaN, h: 2 } });
  assert.equal(big.text.length, 200);
  assert.equal(big.path.length, 300);
  assert.equal(big.x, 0);
  assert.equal(big.y, 0);
  assert.equal(big.w, 0);
});

test("the chip says what was picked", () => {
  assert.equal(describePick({ tag: "button", text: "Buy" }), '<button> "Buy"');
  assert.equal(describePick({ tag: "img", text: "" }), "<img>");
});
