// Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { parseSlash, SLASH_HELP } from "../../web/slash.js";

const skills = ["roblox-luau", "skill-creator"];
const p = (t) => parseSlash(t, skills);

test("plain text is not a command", () => {
  assert.equal(p("hello /mini"), null);
  assert.equal(p(""), null);
});
test("model switches", () => {
  assert.deepEqual(p("/nano"), { action: "model", arg: "xyro-nano", rest: "" });
  assert.deepEqual(p("/xyro"), { action: "model", arg: "xyro", rest: "" });
  assert.deepEqual(p("/pro"), { action: "model", arg: "xyro-pro", rest: "" });
  assert.deepEqual(p("/max  explain this"), { action: "model", arg: "xyro-max", rest: "explain this" });
  assert.deepEqual(p("/ultra"), { action: "model", arg: "xyro-ultra", rest: "" });
  assert.deepEqual(p("/mini"), { action: "model", arg: "xyro", rest: "" });      // the old name still works
});
test("plan, compact, clear, undo, skills, agents, help", () => {
  for (const a of ["plan", "compact", "clear", "undo", "skills", "agents", "help"]) assert.equal(p("/" + a).action, a);
});
test("effort needs a real level", () => {
  assert.deepEqual(p("/effort high"), { action: "effort", arg: "high", rest: "" });
  assert.equal(p("/effort turbo").action, "unknown");
});
test("project takes the rest as a path", () => {
  assert.deepEqual(p('/project C:\Games\My Obby'), { action: "project", arg: "C:\Games\My Obby", rest: "" });
  assert.deepEqual(p("/project"), { action: "project", arg: "", rest: "" });
});
test("skills by name", () => {
  assert.deepEqual(p("/roblox-luau make a part spawner"), { action: "skill", arg: "roblox-luau", rest: "make a part spawner" });
});
test("unknown commands", () => {
  assert.deepEqual(p("/frobnicate x"), { action: "unknown", arg: "frobnicate", rest: "x" });
});
test("help text lists every command", () => {
  for (const c of ["/nano", "/pro", "/plan", "/effort", "/compact", "/clear", "/project", "/undo", "/skills", "/agents", "/help"]) assert.ok(SLASH_HELP.includes(c));
});
test("design opens the Design page", () => {
  assert.deepEqual(p("/design"), { action: "design", arg: "", rest: "" });
  assert.deepEqual(p("/Design"), { action: "design", arg: "", rest: "" });
  assert.ok(SLASH_HELP.includes("/design"));
});

test("a model's own chosen command switches to it; old commands still work", () => {
  const models = [{ id: "xyro-nano", command: "/nyx" }, { id: "xyro", command: "/elara" }];
  assert.deepEqual(parseSlash("/nyx hi there", [], models), { action: "model", arg: "xyro-nano", rest: "hi there" });
  assert.deepEqual(parseSlash("/Elara", [], models), { action: "model", arg: "xyro", rest: "" });
  assert.deepEqual(parseSlash("/nano", [], models), { action: "model", arg: "xyro-nano", rest: "" });
  assert.equal(parseSlash("/plan", [], [{ id: "xyro", command: "/plan" }]).action, "plan");
});

test("/auto starts a task that needs only one approved plan", () => {
  assert.deepEqual(parseSlash("/auto tidy my game's scripts", []), { action: "auto", arg: "", rest: "tidy my game's scripts" });
  assert.equal(parseSlash("/auto", []).action, "auto");
  assert.match(SLASH_HELP, /\/auto/);
});
