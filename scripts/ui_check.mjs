// Drives the running Xyro site in headless Edge (Chrome DevTools Protocol) and checks things a person
// would do with the mouse. Needs the site running:  node scripts/ui_check.mjs
// Only some checks:  node scripts/ui_check.mjs chat | design | settings
// Another address:   set XYRO_SITE=http://127.0.0.1:8899/
// Prints PASS/FAIL per check; exit code 1 if any failed.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const SITE = process.env.XYRO_SITE || "http://127.0.0.1:8800/";
const ONLY = process.argv[2] || "";             // "", "chat", "design" or "settings"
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

  if (!ONLY || ONLY === "chat") await chatChecks();
  if (!ONLY || ONLY === "design") await designChecks();
  if (!ONLY || ONLY === "settings") await settingsChecks();
} catch (e) {
  check("ui_check ran", false, String(e));
} finally {
  ws?.close(); edge.kill();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch {}
}
process.exit(results.every(Boolean) ? 0 : 1);

async function chatChecks() {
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
}

// 3. Xyro Design: a hand-made frame renders on the canvas, inside a sandbox that can't reach the site.
async function designChecks() {
  const project = "ui_check " + (Date.now() % 100000);
  const marker = "ui-check-" + Date.now();
  // The frame's own script tries to read the Design page and its token, then reports what it got.
  const frame = `<!DOCTYPE html><html><body><h1 id="m">${marker}</h1><script>
    var page, token;
    try { page = parent.document.title; page = "read"; } catch (e) { page = "blocked"; }
    try { token = parent.XYRO_TOKEN ? "visible" : "hidden"; } catch (e) { token = "hidden"; }
    parent.postMessage({ xyroCheck: page, token: token }, "*");
  </script></body></html>`;
  // Collect messages from frames from the start of every page load.
  await send("Page.addScriptToEvaluateOnNewDocument", { source: "window.__frameMsgs = []; addEventListener('message', (e) => window.__frameMsgs.push(e.data));" });
  await send("Emulation.setDeviceMetricsOverride", { width: 1300, height: 900, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: SITE + "design" });
  const loaded = await until(`!!window.XYRO_TOKEN && !!document.querySelector("#projects")`);
  check("design page opens", loaded);
  if (!loaded) return;
  const call = (method, path, body) => js(`fetch(${JSON.stringify(path)}, { method: ${JSON.stringify(method)},
    headers: { "x-xyro-token": window.XYRO_TOKEN, "content-type": "application/json" },
    body: ${body ? JSON.stringify(JSON.stringify(body)) : "undefined"} }).then((r) => r.status)`);
  const p = encodeURIComponent(project);
  try {
    const made = await call("POST", "/api/design/projects", { name: project });
    const saved = await call("PUT", `/api/design/frame/${p}/Check`, { html: frame, device: "phone" });
    check("design project and frame made through the API", made === 200 && saved === 200, `status ${made}, ${saved}`);
    await send("Page.navigate", { url: `${SITE}design?project=${p}` });
    const rendered = await until(`!!document.querySelector(".frame iframe")?.srcdoc.includes(${JSON.stringify(marker)})`);
    check("the frame renders on the canvas", rendered);
    const sandbox = await js(`document.querySelector(".frame iframe")?.getAttribute("sandbox")`);
    check("the frame is sandboxed with scripts only", sandbox === "allow-scripts", `sandbox="${sandbox}"`);
    const reported = await until(`window.__frameMsgs.some((m) => m && m.xyroCheck)`);
    const msg = reported ? await js(`window.__frameMsgs.find((m) => m && m.xyroCheck)`) : null;
    check("the frame's script ran", reported);
    check("the frame can't read the page (parent.document)", msg?.xyroCheck === "blocked" && msg?.token === "hidden",
      JSON.stringify(msg));
    check("the page can't reach into the frame either (cross-origin)",
      await js(`document.querySelector(".frame iframe").contentDocument === null`));
  } finally {
    await call("DELETE", `/api/design/project/${p}`);
    await js(`localStorage.removeItem("xyro.design.project")`);
  }
}

async function settingsChecks() {
  // Settings → Personality: on shows each model's chosen name; off brings the plain names back.
  await open(1300);
  const names = () => js(`[...document.querySelectorAll("#model-picker .model .name")].map((n) => n.textContent).join(",")`);
  await clickAt("#open-settings");
  const shown = await until(`!document.querySelector("#settings-panel").hidden && document.querySelector("#settings-panel").dataset.loaded === "1"`);
  check("Settings panel opens", shown);
  const wasOn = await js(`document.querySelector("#set-personality").checked`);
  check("Personality is on (the default)", wasOn);
  if (!wasOn) {                                      // leave it as the owner has it: only test from "on"
    return;
  }
  const onNames = await names();
  check("Personality on: chosen names in the model picker", onNames.includes("Nyx") && onNames.includes("Elara"), onNames);
  const toggle = () => js(`document.querySelector("#set-personality").click()`);   // runs the page's own handler
  await toggle();
  await until(`document.querySelector("#settings-status").textContent.includes("Personality is off")`, 30000);
  const offNames = await names();
  check("Personality off: plain names come back", offNames.includes("Xyro Nano") && !offNames.includes("Nyx"), offNames);
  await toggle();                                    // leave it as the owner had it
  await until(`document.querySelector("#settings-status").textContent.includes("Personality is on")`, 30000);
  const again = await names();
  const status = await js(`document.querySelector("#settings-status").textContent + " / checked=" + document.querySelector("#set-personality").checked`);
  check("Personality back on", again.includes("Nyx"), again + " | " + status);
  let saved = await js(`fetch("/api/settings", { headers: { "x-xyro-token": window.XYRO_TOKEN } }).then((r) => r.json())`);
  if (saved.personality !== true) {                  // never leave the owner's setting changed
    await js(`fetch("/api/settings", { method: "POST", headers: { "x-xyro-token": window.XYRO_TOKEN, "content-type": "application/json" }, body: JSON.stringify({ personality: true }) })`);
  }
  check("the owner's setting is left on", saved.personality === true, JSON.stringify(saved));
}
