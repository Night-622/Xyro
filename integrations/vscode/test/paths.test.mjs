import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import os from "node:os";
import { diffTarget, isInside, DIFF_TOOLS } from "../out/paths.js";

const project = path.join(os.tmpdir(), "My Game");

test("write and edit tools name their file in `path`, copy and move in `destination`", () => {
  assert.deepEqual(DIFF_TOOLS, { write_file: "path", edit_file: "path", copy_path: "destination", move_path: "destination" });
});

test("a relative path is inside the project", () => {
  assert.equal(diffTarget("write_file", { path: "src/a.lua" }, project), path.join(project, "src", "a.lua"));
  assert.equal(diffTarget("edit_file", { path: ' "b.lua" ' }, project), path.join(project, "b.lua"));
  assert.equal(diffTarget("copy_path", { source: "x", destination: "c.lua" }, project), path.join(project, "c.lua"));
});

test("an absolute path inside the project counts, outside doesn't", () => {
  assert.equal(diffTarget("write_file", { path: path.join(project, "a.lua") }, project), path.join(project, "a.lua"));
  assert.equal(diffTarget("write_file", { path: path.join(os.tmpdir(), "elsewhere.lua") }, project), null);
  assert.equal(diffTarget("write_file", { path: "../escape.lua" }, project), null);
});

test("other tools, missing args and no project give nothing", () => {
  assert.equal(diffTarget("read_file", { path: "a.lua" }, project), null);
  assert.equal(diffTarget("delete_path", { path: "a.lua" }, project), null);
  assert.equal(diffTarget("write_file", {}, project), null);
  assert.equal(diffTarget("write_file", { path: 5 }, project), null);
  assert.equal(diffTarget("write_file", { path: "a.lua" }, undefined), null);
});

test("'Xyro Files/...' means Xyro's own folder, not the project", () => {
  assert.equal(diffTarget("write_file", { path: "Xyro Files/a.lua" }, project), null);
});

test("isInside", () => {
  assert.ok(isInside(path.join(project, "a", "b"), project));
  assert.ok(!isInside(project + "-other", project));
  assert.ok(!isInside(project, project));
  if (process.platform === "win32") assert.ok(isInside(path.join(project.toUpperCase(), "a"), project));
});

test("names that start with two dots are still inside", () => {
  assert.equal(isInside(path.join(project, "..hidden.lua"), project), true);
  assert.equal(isInside(path.join(project, "..", "outside.lua"), project), false);
});

test("~ and %VARS% are expanded like the server does", () => {
  process.env.XYRO_TEST_DIR = project;
  assert.equal(diffTarget("write_file", { path: "%XYRO_TEST_DIR%" + path.sep + "a.lua" }, project), path.join(project, "a.lua"));
  const home = os.homedir();
  const inHome = path.join(home, "xyro-test-project");
  assert.equal(diffTarget("write_file", { path: "~/xyro-test-project/b.lua" }, inHome), path.join(inHome, "b.lua"));
});
