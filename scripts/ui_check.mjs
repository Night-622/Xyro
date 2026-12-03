// Drives the running Xyro site in headless Edge (Chrome DevTools Protocol) and checks things a person
// would do with the mouse. Needs the site running:  node scripts/ui_check.mjs
// Prints PASS/FAIL per check; exit code 1 if any failed.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const SITE = "http://127.0.0.1:8800/";
const EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const PORT = 9333;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const profile = mkdtempSync(join(tmpdir(), "xyro-ui-"));
const edge = spawn(EDGE, ["--headless=new", "--disable-gpu", `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${profile}`, "--no-first-run", "about:blank"], { stdio: "ignore" });

let ws, nextId = 0;
const pending = new Map();
function send(method, params = {}) {
  const id = ++nextId;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}
async function js(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
async function until(expr, ms = 8000) {
  for (const t0 = Date.now(); Date.now() - t0 < ms; await sleep(100)) if (await js(expr)) return true;
  return false;
}
async function clickAt(selector, clickCount = 1) {
  const box = await js(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
    return { x: r.left + Math.min(20, r.width / 2), y: r.top + r.height / 2 }; })()`);
  for (let n = 1; n <= clickCount; n++) {          // a real double-click: click, click(count 2) → dblclick
    await send("Input.dispatchMouseEvent", { type: "mousePressed", x: box.x, y: box.y, button: "left", clickCount: n });
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: box.x, y: box.y, button: "left", clickCount: n });
  }
}
async function open(width) {
  await send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: SITE });
  await until("document.querySelectorAll('#chat-list .chat-item').length > 0");
}

const results = [];
const check = (name, ok, detail = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`); };

try {
  let target;
  for (let i = 0; i < 50 && !target; i++) {
    try { target = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((t) => t.type === "page"); } catch { await sleep(200); }
  }
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id).resolve(d.result || {}); pending.delete(d.id); } };
  await send("Page.enable"); await send("Runtime.enable");

  // 1. Double-click a chat title, type a new name, press Enter: the chat is renamed.
  await open(1300);
  const sel = "#chat-list .chat-item span";          // the first chat (visible; the list scrolls)
  const before = await js(`document.querySelector(${JSON.stringify(sel)}).textContent`);
  const id = await js(`document.querySelector("#chat-list .chat-item").dataset.id`);
  await clickAt(sel, 2);
  await sleep(600);                                  // let the click's chat load finish
  const editing = await js(`document.activeElement?.classList.contains("rename") || false`);
  const newName = "Renamed by ui_check " + Date.now() % 10000;
  if (editing) {
    await send("Input.insertText", { text: "" });
    await js(`document.activeElement.value = ${JSON.stringify(newName)}`);
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
  }
  const renamed = editing && await until(`fetch("/api/sessions", { headers: { "x-xyro-token": window.XYRO_TOKEN } })
      .then((r) => r.json()).then((l) => l.find((c) => c.id === ${JSON.stringify(id)})?.title === ${JSON.stringify(newName)})`);
  check("double-click rename", renamed, editing ? "" : "the rename box didn't stay open");
  if (renamed) {                                      // put the old title back
    await js(`fetch("/api/session/${id}", { method: "PATCH", headers: { "x-xyro-token": window.XYRO_TOKEN,
      "content-type": "application/json" }, body: JSON.stringify({ title: ${JSON.stringify(before)} }) })`);
  }

  // 2. Narrow window: open the sidebar with ☰, pick a chat: the sidebar gets out of the way.
  await open(700);
  await clickAt("#toggle-side");
  const opened = await until(`document.body.classList.contains("side-open")`, 2000);
  await clickAt("#chat-list .chat-item span");
  const closedAfterPick = await until(`!document.body.classList.contains("side-open")`, 3000);
  check("narrow sidebar closes after picking a chat", opened && closedAfterPick, opened ? "" : "☰ didn't open it");
  await clickAt("#toggle-side");
  await until(`document.body.classList.contains("side-open")`, 2000);
  await send("Input.dispatchMouseEvent", { type: "mousePressed", x: 650, y: 400, button: "left", clickCount: 1 });
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: 650, y: 400, button: "left", clickCount: 1 });
  check("narrow sidebar closes on a click outside it", await until(`!document.body.classList.contains("side-open")`, 2000));
} catch (e) {
  check("ui_check ran", false, String(e));
} finally {
  ws?.close(); edge.kill();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch {}
}
process.exit(results.every(Boolean) ? 0 : 1);
