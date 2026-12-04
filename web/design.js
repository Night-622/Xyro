// Xyro Design: projects on the left, a zoom/pan canvas of live frames, and an instruction box.
// Design HTML comes from a model, so it is untrusted: it only ever goes into a sandboxed iframe
// (scripts allowed, never same-origin), so it can't read this page, its token or call /api.
// Everything else on the page is set with textContent.

const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const api = (path, opts = {}) => fetch(path, { ...opts, headers: { "x-xyro-token": window.XYRO_TOKEN, ...(opts.body ? { "content-type": "application/json" } : {}), ...(opts.headers || {}) } });
const enc = encodeURIComponent;
const DEVICE_NAMES = { desktop: "Desktop", tablet: "Tablet", phone: "Phone" };
import { withPicker, cleanPick, describePick } from "./designpick.js";

const state = {
  project: null, data: null, frames: new Map(), sel: null, busy: false, sid: null,
  view: { x: 60, y: 60, z: 0.3 },
};

async function errorText(r) {
  try { const j = await r.json(); return j.detail || `${r.status}`; } catch { return `${r.status}`; }
}
function toast(text, bad = false) {
  const t = el("div", "d-toast" + (bad ? " bad" : ""), text);
  document.body.append(t);
  setTimeout(() => t.remove(), 4000);
}

// ---------- projects ----------
async function loadProjects() {
  let list = [];
  try { list = await (await api("/api/design/projects")).json(); } catch { return; }
  const nav = $("#projects"); nav.replaceChildren();
  if (!list.length) nav.append(el("div", "dim pad", "No projects yet. Make one above."));
  for (const p of list) {
    const row = el("div", "chat-item" + (p.name === state.project ? " active" : ""));
    row.append(el("span", null, p.name), el("small", "dim", String(p.frames)));
    const del = el("button", "del", "✕"); del.title = "Delete this project";
    del.onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(`Delete the design project “${p.name}” and all its frames?`)) return;
      const r = await api(`/api/design/project/${enc(p.name)}`, { method: "DELETE" });
      if (!r.ok) return toast(`Couldn't delete: ${await errorText(r)}`, true);
      if (state.project === p.name) closeProject();
      loadProjects();
    };
    row.append(del);
    row.onclick = () => openProject(p.name);
    nav.append(row);
  }
}
function closeProject() {
  state.project = null; state.data = null; state.sid = null; deselect();
  for (const f of state.frames.values()) f.el.remove();
  state.frames.clear();
  localStorage.removeItem("xyro.design.project");
  $("#project-name").textContent = "No project open"; $("#frame-count").textContent = "";
  $("#notes-box").hidden = true; $("#empty").hidden = false;
}
async function openProject(name) {
  if (state.busy) return toast("Wait for Xyro to finish (or stop it) before switching projects.");
  if (state.project !== name) {
    closeProject();
    state.project = name;
  }
  localStorage.setItem("xyro.design.project", name);
  const ok = await refreshProject();
  if (!ok) { closeProject(); loadProjects(); return; }
  $("#notes").value = state.data.notes || "";
  $("#notes-box").hidden = false;
  loadProjects();
  fit();
}
async function refreshProject() {
  if (!state.project) return false;
  const r = await api(`/api/design/project/${enc(state.project)}`);
  if (!r.ok) { toast(`Couldn't open the project: ${await errorText(r)}`, true); return false; }
  state.data = await r.json();
  state.sid = state.data.chat;
  $("#project-name").textContent = state.data.name;
  const n = state.data.frames.length;
  $("#frame-count").textContent = n ? `· ${n} frame${n === 1 ? "" : "s"}` : "· no frames yet";
  $("#empty").hidden = n > 0;
  renderFrames();
  return true;
}

// ---------- frames on the canvas ----------
function renderFrames() {
  const seen = new Set();
  for (const info of state.data.frames) {
    seen.add(info.name);
    let f = state.frames.get(info.name);
    if (!f) { f = makeFrame(info); state.frames.set(info.name, f); }
    const fresh = f.info.version !== info.version || f.info.device !== info.device || !f.loaded;
    f.info = info;
    placeFrame(f);
    if (fresh) loadFrameHtml(f);
  }
  for (const [name, f] of state.frames) if (!seen.has(name)) { f.el.remove(); state.frames.delete(name); }
  if (state.sel && !state.frames.has(state.sel)) deselect();
  else if (state.sel) showSelection();
}
function makeFrame(info) {
  const box = el("div", "frame");
  const head = el("div", "f-head");
  const name = el("span", "f-name"), meta = el("span", "f-meta");
  head.append(name, meta);
  const body = el("div", "f-body");
  const iframe = document.createElement("iframe");
  iframe.setAttribute("sandbox", "allow-scripts");      // scripts only, never same-origin: see the top of this file
  iframe.setAttribute("referrerpolicy", "no-referrer");
  iframe.title = info.name;
  const shield = el("div", "shield");                   // catches clicks until the frame is selected
  shield.title = "Click to select; select it to scroll and click inside";
  body.append(iframe, shield);
  box.append(head, body);
  $("#world").append(box);
  const f = { el: box, head, name, meta, body, iframe, info, loaded: false };
  shield.onclick = () => select(f.info.name);
  head.onpointerdown = (e) => dragFrame(e, f);
  return f;
}
function placeFrame(f) {
  const i = f.info;
  f.el.style.left = `${i.x}px`; f.el.style.top = `${i.y}px`;
  f.body.style.width = `${i.width}px`; f.body.style.height = `${i.height}px`;
  f.name.textContent = i.name; f.iframe.title = i.name;
  f.meta.textContent = `${DEVICE_NAMES[i.device] || i.device} · ${i.width}×${i.height} · v${i.version}`;
  f.el.classList.toggle("selected", state.sel === i.name);
}
async function loadFrameHtml(f) {
  const want = f.info.version;
  const r = await api(`/api/design/frame/${enc(state.project)}/${enc(f.info.name)}`);
  if (!r.ok) return;
  const j = await r.json();
  if (f.info.version !== want && j.version !== f.info.version) return;   // a newer load is on its way
  f.iframe.setAttribute("sandbox", "allow-scripts");
  f.iframe.srcdoc = withPicker(j.html);                  // the design, in its sandbox (+ the Point helper, never saved)
  f.loaded = true;
}
function flash(name) {
  const f = state.frames.get(name); if (!f) return;
  f.el.classList.remove("flash"); void f.el.offsetWidth; f.el.classList.add("flash");
}

// ---------- selection and frame actions ----------
function select(name) {
  state.sel = name;
  for (const f of state.frames.values()) f.el.classList.toggle("selected", f.info.name === name);
  $("#variations").value = "1";
  showSelection();
}
// ---------- Point: click an element in the selected frame ----------
function setPointing(on) {
  state.pointing = !!on;
  $("#f-point").classList.toggle("active", state.pointing);
  for (const f of state.frames.values()) f.iframe.contentWindow?.postMessage({ xyroPoint: state.pointing && f.info.name === state.sel }, "*");
}
function setPointed(p) {
  state.pointed = p;
  $("#pointed").hidden = !p;
  if (p) $("#pointed-name").textContent = describePick(p);
}
window.addEventListener("message", (e) => {
  const f = state.frames.get(state.sel);
  if (!state.pointing || !f || e.source !== f.iframe.contentWindow) return;    // only the selected frame, only when asked
  const p = cleanPick(e.data);
  if (!p) return;
  setPointed(p);
  setPointing(false);
  $("#input").focus();
});

function deselect() {
  setPointing(false);
  setPointed(null);
  state.sel = null;
  for (const f of state.frames.values()) f.el.classList.remove("selected");
  $("#frame-bar").hidden = true; $("#target").hidden = true;
}
function showSelection() {
  const f = state.frames.get(state.sel); if (!f) return deselect();
  $("#frame-bar").hidden = false; $("#target").hidden = false;
  $("#sel-name").textContent = f.info.name; $("#target-name").textContent = f.info.name;
  $("#sel-meta").textContent = `${DEVICE_NAMES[f.info.device] || f.info.device} · version ${f.info.version}`;
  $("#f-undo").disabled = f.info.versions < 2;
}
async function frameAction(action, body = {}) {
  if (!state.sel) return null;
  const r = await api(`/api/design/frame/${enc(state.project)}/${enc(state.sel)}/${action}`, { method: "POST", body: JSON.stringify(body) });
  if (!r.ok) { toast(await errorText(r), true); return null; }
  return r.json();
}
$("#f-rename").onclick = async () => {
  const now = state.sel; if (!now) return;
  const name = prompt("New name for this frame:", now);
  if (!name || name.trim() === now) return;
  const j = await frameAction("rename", { name });
  if (!j) return;
  const f = state.frames.get(now);
  state.frames.delete(now); f.info = { ...f.info, name: j.name }; state.frames.set(j.name, f);
  state.sel = j.name;
  await refreshProject();
};
$("#f-duplicate").onclick = async () => { const j = await frameAction("duplicate"); if (j) { await refreshProject(); select(j.name); flash(j.name); } };
$("#f-undo").onclick = async () => { const j = await frameAction("undo"); if (j) { await refreshProject(); flash(state.sel); } };
$("#f-delete").onclick = async () => {
  if (!state.sel || !confirm(`Delete the frame “${state.sel}” and all its versions?`)) return;
  if (await frameAction("delete")) { deselect(); await refreshProject(); loadProjects(); }
};
$("#f-close").onclick = deselect;
$("#f-point").onclick = () => setPointing(!state.pointing);
$("#pointed-clear").onclick = () => setPointed(null);
$("#target-clear").onclick = deselect;
async function download(ext) {
  const name = state.sel; if (!name) return;
  const btn = ext === "png" ? $("#f-png") : $("#f-html");
  btn.disabled = true; const label = btn.textContent; if (ext === "png") btn.textContent = "Making PNG…";
  try {
    const r = await api(`/api/design/export/${enc(state.project)}/${enc(name)}.${ext}`);
    if (!r.ok) return toast(`Export failed: ${await errorText(r)}`, true);
    const url = URL.createObjectURL(await r.blob());
    const a = el("a"); a.href = url; a.download = `${name}.${ext}`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } finally { btn.disabled = false; btn.textContent = label; }
}
$("#f-html").onclick = () => download("html");
$("#f-png").onclick = () => download("png");

// ---------- canvas: zoom and pan ----------
function applyView() {
  const { x, y, z } = state.view;
  const w = $("#world");
  w.style.transform = `translate(${x}px, ${y}px) scale(${z})`;
  w.style.setProperty("--z", z);
  $("#zoom-level").textContent = `${Math.round(z * 100)}%`;
}
function zoomAt(factor, cx, cy) {
  const v = state.view;
  const z = Math.min(2, Math.max(0.05, v.z * factor));
  v.x = cx - ((cx - v.x) * z) / v.z; v.y = cy - ((cy - v.y) * z) / v.z; v.z = z;
  applyView();
}
function zoomCenter(factor) { const r = $("#canvas").getBoundingClientRect(); zoomAt(factor, r.width / 2, r.height / 2); }
function fit() {
  const frames = state.data?.frames || [];
  const r = $("#canvas").getBoundingClientRect();
  if (!frames.length) { state.view = { x: 60, y: 60, z: 0.3 }; return applyView(); }
  const minX = Math.min(...frames.map((f) => f.x)), minY = Math.min(...frames.map((f) => f.y)) - 40;
  const maxX = Math.max(...frames.map((f) => f.x + f.width)), maxY = Math.max(...frames.map((f) => f.y + f.height));
  const pad = 48;
  const z = Math.min(1, Math.max(0.05, Math.min((r.width - 2 * pad) / (maxX - minX), (r.height - 2 * pad) / (maxY - minY))));
  state.view = { z, x: (r.width - (maxX - minX) * z) / 2 - minX * z, y: (r.height - (maxY - minY) * z) / 2 - minY * z };
  applyView();
}
$("#zoom-in").onclick = () => zoomCenter(1.25);
$("#zoom-out").onclick = () => zoomCenter(0.8);
$("#zoom-reset").onclick = () => { const r = $("#canvas").getBoundingClientRect(); zoomAt(1 / state.view.z, r.width / 2, r.height / 2); };
$("#zoom-fit").onclick = fit;
$("#canvas").addEventListener("wheel", (e) => {
  e.preventDefault();
  const r = $("#canvas").getBoundingClientRect();
  if (e.ctrlKey || e.metaKey) zoomAt(Math.exp(-e.deltaY * 0.002), e.clientX - r.left, e.clientY - r.top);
  else { state.view.x -= e.deltaX; state.view.y -= e.deltaY; applyView(); }
}, { passive: false });
$("#canvas").addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || (e.target !== $("#canvas") && e.target !== $("#world"))) return;
  const start = { x: e.clientX, y: e.clientY, vx: state.view.x, vy: state.view.y };
  let moved = false;
  document.body.classList.add("panning");
  const move = (m) => {
    if (Math.abs(m.clientX - start.x) + Math.abs(m.clientY - start.y) > 3) moved = true;
    state.view.x = start.vx + m.clientX - start.x; state.view.y = start.vy + m.clientY - start.y; applyView();
  };
  const up = () => {
    document.body.classList.remove("panning");
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    if (!moved) deselect();                              // a plain click on empty canvas
  };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
});
function dragFrame(e, f) {
  if (e.button !== 0) return;
  e.preventDefault();
  select(f.info.name);
  const start = { x: e.clientX, y: e.clientY, fx: f.info.x, fy: f.info.y };
  let moved = false;
  document.body.classList.add("panning");
  const move = (m) => {
    moved = true;
    f.info.x = Math.round(start.fx + (m.clientX - start.x) / state.view.z);
    f.info.y = Math.round(start.fy + (m.clientY - start.y) / state.view.z);
    placeFrame(f);
  };
  const up = async () => {
    document.body.classList.remove("panning");
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    if (moved) await frameAction("move", { x: f.info.x, y: f.info.y });
  };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.activeElement?.tagName !== "TEXTAREA") deselect();
});

// ---------- models ----------
async function loadModels() {
  let r;
  try { r = await (await fetch("/api/models")).json(); } catch { return; }
  const sel = $("#model"); sel.replaceChildren();
  for (const m of r.models.filter((m) => m.available)) {
    const o = el("option", null, m.display + (m.media ? " · makes images" : "")); o.value = m.id; sel.append(o);
  }
  const saved = localStorage.getItem("xyro.design.model");
  sel.value = [...sel.options].some((o) => o.value === saved) ? saved : r.default;
  if (!sel.value && sel.options.length) sel.selectedIndex = 0;
}
$("#model").onchange = () => localStorage.setItem("xyro.design.model", $("#model").value);
$("#effort").value = localStorage.getItem("xyro.design.effort") || "medium";
$("#effort").onchange = () => localStorage.setItem("xyro.design.effort", $("#effort").value);

// ---------- the progress line (same wording as the chat page) ----------
const fmtTime = (s) => { s = Math.max(0, Math.round(s)); const m = Math.floor(s / 60); return m ? `${m}:${String(s % 60).padStart(2, "0")}` : `${s}s`; };
function readingText(ev) {
  if (ev.total && ev.cached >= ev.total) return "Using saved instructions";
  const pct = ev.total ? Math.floor((100 * ev.processed) / ev.total) : 0;
  const left = ev.eta_s == null ? "" : ev.eta_s < 60 ? ` · about ${Math.max(1, Math.round(ev.eta_s))} s left` : ` · about ${Math.round(ev.eta_s / 60)} min left`;
  return `Reading your message ${pct}% · ${ev.processed.toLocaleString()} / ${ev.total.toLocaleString()} tokens${left}`;
}
function setProg(text, elapsed) {
  const p = $("#progress");
  p.dataset.base = text;
  p.textContent = elapsed ? `${text} · ${fmtTime(elapsed)}` : text;
}
const TOOL_WORDS = { design_frame: (a) => `Designing “${a?.name || "a frame"}”`, generate_image: () => "Making an image for the design", load_skill: () => "Reading the design guide" };

// ---------- sending an instruction ----------
function replyLine(text, cls) { const r = $("#reply"); r.hidden = false; const d = el("div", cls, text); r.append(d); r.scrollTop = r.scrollHeight; return d; }
function setBusy(b) { state.busy = b; $("#send").hidden = b; $("#stop").hidden = !b; }
async function send() {
  if (state.busy) return;
  const text = $("#input").value.trim();
  if (!text) return;
  if (!state.project) return toast("Make or pick a project first (on the left).");
  if (!$("#model").value) return toast("No model is available yet.", true);
  $("#input").value = "";
  const reply = $("#reply"); reply.replaceChildren(); reply.hidden = false;
  replyLine(text, "you");
  const out = replyLine("", "xyro");
  setBusy(true); setProg("Starting…");
  const body = { project: state.project, message: text, model: $("#model").value, effort: $("#effort").value,
    device: $("#device").value, variations: Number($("#variations").value), frame: state.sel || null,
    pointed: state.sel ? state.pointed : null };
  setPointed(null);
  try {
    const res = await api("/api/design/chat", { method: "POST", body: JSON.stringify(body) });
    if (!res.ok) throw new Error(await errorText(res));
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf("\n\n")) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 2);
        if (line.startsWith("data: ")) await handle(JSON.parse(line.slice(6)), out);
      }
    }
  } catch (e) { replyLine(String(e.message || e), "bad"); }
  finally { setBusy(false); setProg(""); loadProjects(); }
}
async function handle(ev, out) {
  switch (ev.type) {
    case "session": state.sid = ev.id; break;
    case "status": if (ev.text) setProg(ev.text); break;
    case "thinking": if (!$("#progress").dataset.base?.startsWith("Thinking")) setProg("Thinking…"); break;
    case "text": out.textContent += ev.text; $("#reply").scrollTop = $("#reply").scrollHeight; break;
    case "turn_end": if (out.textContent && !out.textContent.endsWith("\n")) out.textContent += "\n"; break;
    case "tool_start": setProg((TOOL_WORDS[ev.name] || (() => `Running ${ev.name}`))(ev.args)); break;
    case "tool_end": if (!ev.ok) replyLine(`✗ ${ev.name}: ${(ev.text || "").slice(0, 300)}`, "bad"); setProg("Thinking…"); break;
    case "design_frame":
      if (ev.project === state.project) {
        const first = !state.data?.frames.length;
        await refreshProject();
        if (first) fit();
        flash(ev.frame);
      }
      break;
    case "progress": setProg(ev.text); break;
    case "loading": setProg(`Loading ${ev.model}… ${Math.round(ev.fraction * 100)}%`, ev.elapsed); break;
    case "reading": setProg(readingText(ev)); break;
    case "speed": setProg(`Writing · ${ev.tps} tokens/s`); break;
    case "heartbeat": { const p = $("#progress"); if (p.dataset.base) p.textContent = `${p.dataset.base} · ${fmtTime(ev.elapsed)}`; break; }
    case "error": replyLine(ev.text, "bad"); break;
    case "busy": replyLine(`${ev.model} is busy with “${ev.title}”. Only one model fits in memory, so this wasn't sent. Stop that chat or wait, then try again.`, "bad"); break;
    case "approval": approvalCard(ev); break;
    case "question": questionCard(ev); break;
    case "helper": if (ev.event?.type === "tool_start") setProg(`Helper: ${ev.event.name}`); break;
  }
}
$("#send").onclick = send;
$("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
$("#stop").onclick = async () => { if (state.sid) await api(`/api/stop/${enc(state.sid)}`, { method: "POST" }); setProg("Stopping…"); };

// Approvals and questions from Xyro while it designs (writing outside Xyro Files, asking which way to go).
function approvalCard(ev) {
  const c = el("div", "approval");
  c.append(el("h4", null, "⚠ " + ev.title), el("pre", null, (ev.detail || "").slice(0, 4000)));
  const row = el("div", "row");
  const yes = el("button", "primary", "Allow"), no = el("button", null, "Don't allow");
  const answer = async (ok) => { yes.disabled = no.disabled = true; c.classList.add("done"); await api(`/api/approval/${enc(ev.id)}`, { method: "POST", body: JSON.stringify({ approved: ok, always: false }) }); setTimeout(() => c.remove(), 800); };
  yes.onclick = () => answer(true); no.onclick = () => answer(false);
  row.append(yes, no); c.append(row); $("#cards").append(c);
}
function questionCard(ev) {
  const c = el("div", "approval question");
  c.append(el("h4", null, "❓ " + ev.question));
  const opts = el("div", "q-options");
  const picked = new Set();
  const answer = async (answers, other) => {
    c.querySelectorAll("button, input").forEach((b) => (b.disabled = true));
    await api(`/api/answer/${enc(ev.id)}`, { method: "POST", body: JSON.stringify({ answers, other }) });
    c.remove();
  };
  for (const o of ev.options || []) {
    const b = el("button", "q-option"); b.append(el("strong", null, o.label));
    if (o.description) b.append(el("span", null, o.description));
    b.onclick = () => {
      if (!ev.multi) return answer([o.label], "");
      picked.has(o.label) ? picked.delete(o.label) : picked.add(o.label);
      b.classList.toggle("picked", picked.has(o.label));
    };
    opts.append(b);
  }
  const row = el("div", "row");
  const other = el("input"); other.placeholder = "Or type your own answer…";
  const go = el("button", "primary", "Send");
  go.onclick = () => answer([...picked], other.value.trim());
  other.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
  row.append(other, go); c.append(opts, row); $("#cards").append(c);
}

// ---------- new project, notes ----------
$("#new-project").onsubmit = async (e) => {
  e.preventDefault();
  const name = $("#new-name").value.trim(); if (!name) return $("#new-name").focus();
  const r = await api("/api/design/projects", { method: "POST", body: JSON.stringify({ name }) });
  if (!r.ok) return toast(await errorText(r), true);
  $("#new-name").value = "";
  await openProject((await r.json()).name);
  $("#input").focus();
};
$("#notes").addEventListener("change", async () => {
  if (!state.project) return;
  const r = await api(`/api/design/project/${enc(state.project)}`, { method: "PATCH", body: JSON.stringify({ notes: $("#notes").value }) });
  if (r.ok) toast("Notes saved"); else toast(`Couldn't save the notes: ${await errorText(r)}`, true);
});

// ---------- start ----------
applyView();
loadModels();
await loadProjects();
const start = new URLSearchParams(location.search).get("project") || localStorage.getItem("xyro.design.project");
if (start) openProject(start);
