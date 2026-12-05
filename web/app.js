import { marked } from "/static/vendor/marked.esm.js";
import DOMPurify from "/static/vendor/purify.es.mjs";
import { parseSlash, SLASH_HELP } from "/static/slash.js";
import { groupChats, fuzzyScore, matchShortcut, SHORTCUTS } from "/static/nav.js";

const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const api = (path, opts = {}) => fetch(path, { ...opts, headers: { "x-xyro-token": window.XYRO_TOKEN, ...(opts.body && !(opts.body instanceof FormData) ? { "content-type": "application/json" } : {}), ...(opts.headers || {}) } });
const md = (text) => { const d = el("div", "md"); d.innerHTML = DOMPurify.sanitize(marked.parse(text || "")); addCopyButtons(d); return d; };

const IMG = /\.(png|jpe?g|webp|gif|bmp|svg)$/i, VID = /\.(mp4|webm|mov|m4v|ogv)$/i, M3D = /\.(glb|gltf|obj|stl|ply|fbx)$/i;
// The greeting lives in the welcome screen, which is taken out of the page while a chat is open:
// keep our own reference instead of looking it up.
const GREETING = document.getElementById("greeting");
const state = { session: localStorage.getItem("xyro.session") || null, model: localStorage.getItem("xyro.model"), models: [], status: {}, busy: false, attachments: [], filesPath: "", skills: [], chats: [], searchHits: null, queueCount: 0, ctxUsed: 0 };

// Each model has its own colour: its chip, avatar, mood and the header all use it.
const MODEL_COLORS = { "xyro-nano": "#60a5fa", xyro: "#f59e0b", "xyro-pro": "#2dd4bf", "xyro-max": "#a78bfa", "xyro-ultra": "#f472b6" };
const EXTRA_COLORS = ["#34d399", "#fb923c", "#e879f9", "#38bdf8"];
const modelColor = (id) => MODEL_COLORS[id] || EXTRA_COLORS[Math.abs([...String(id)].reduce((h, c) => h * 31 + c.charCodeAt(0), 7)) % EXTRA_COLORS.length];
const currentModel = () => state.models.find((x) => x.id === state.model);
const fmtK = (n) => n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1)}k` : String(n);

// ---------- models ----------
async function loadModels() {
  const r = await (await fetch("/api/models")).json();
  state.models = r.models;
  if (!state.model || !r.models.find((m) => m.id === state.model)) state.model = r.default;
  applyStatus(r);
}
function applyStatus(r) {
  state.status = r.status || {};
  state.queueCount = r.queued || 0; updateQueueIndicator();
  if (r.gpu !== undefined) $("#hw").textContent = r.gpu ? `local · ${r.gpu}` : "local";
  renderModels(state.status);
}
function pickModel(id) { state.model = id; localStorage.setItem("xyro.model", id); renderModels(state.status); }
function renderModels(status = state.status) {
  const box = $("#model-picker"); box.innerHTML = "";
  for (const m of state.models) {
    const b = el("button", "model" + (m.id === state.model ? " active" : ""));
    b.style.setProperty("--mc", modelColor(m.id));
    b.setAttribute("role", "radio"); b.setAttribute("aria-checked", m.id === state.model);
    const loaded = status.current === m.id;
    const dotCls = !m.available ? "missing" : loaded ? (status.state === "ready" ? "ready" : status.state === "loading" ? "loading" : "") : "";
    const name = el("span", "name"); name.append(el("span", "dot " + dotCls), m.display);
    b.append(name);
    b.title = `${m.display} (${m.command}): ${m.available ? m.role : "not downloaded yet"}`
      + `${m.media ? " · makes images, video, 3D" : ""}${m.vision ? " · sees images" : ""}`
      + `${loaded && status.state === "ready" ? " · loaded now" : loaded && status.state === "loading" ? " · loading" : ""}`;
    b.disabled = !m.available;
    b.onclick = () => pickModel(m.id);
    box.append(b);
  }
  updateHint();
}
// Everything that names the chosen model: header badge, mood, status strip, composer, greeting.
function updateHint() {
  const m = currentModel(); if (!m) return;
  const color = modelColor(m.id);
  for (const sel of ["#model-badge", ".st-model", "#mood"]) document.querySelector(sel).style.setProperty("--mc", color);
  document.querySelectorAll(".mname").forEach((n) => (n.textContent = m.display));
  $("#model-badge").title = m.role || "";
  const mood = $("#mood"); mood.textContent = m.mood || ""; mood.hidden = !m.mood; mood.title = m.mood ? `${m.display} feels ${m.mood}` : "";
  $("#input").placeholder = `Message ${m.display}…`;
  const slow = m.id === "xyro-ultra" ? "Ultra is huge: about a minute to load, minutes to read your message, then about 3 s per word. Best for big jobs you can leave running." :
               m.id === "xyro-max" ? "Max streams from disk: slower, but deep." : "";
  if (GREETING) GREETING.textContent = m.greeting ? `${m.display}: “${m.greeting}”` : "";
  $("#hint").textContent = [slow, m.media ? "Can make images, video and 3D." : "", m.vision ? "Can see images." : ""].filter(Boolean).join("  ");
  updateCtx();
}
// How much of the model's memory the open chat uses (measured after each reply).
function updateCtx() {
  const m = currentModel();
  if (!m || !m.ctx) { $("#ctx-meter").textContent = ""; return; }
  const limit = state.ctxUsed > m.ctx && m.max_ctx > m.ctx ? m.max_ctx : m.ctx;   // it grows its memory when a chat needs it
  $("#ctx-meter").textContent = `${fmtK(state.ctxUsed)} / ${fmtK(limit)} context`;
}

function updateQueueIndicator() {
  $("#queue-count").textContent = state.queueCount;
  $("#queue-indicator").classList.toggle("visible", state.queueCount > 0);
}
// ---------- chats ----------
async function loadChats() {
  try { state.chats = await (await api("/api/sessions")).json(); } catch { return; }
  renderChats();
}
// The chat list: grouped by date (pinned first), filtered by the search box. All text via textContent.
function renderChats() {
  if (state.renaming) return;                              // don't pull the list out from under a rename box
  const nav = $("#chat-list"); nav.replaceChildren();
  const q = $("#chat-search").value.trim();
  if (state.searchHits) {                                  // results of searching inside messages
    nav.append(el("div", "side-label", `Messages containing "${q}"`));
    if (!state.searchHits.length) nav.append(el("div", "dim pad", "Nothing found."));
    for (const h of state.searchHits) {
      const row = el("div", "chat-item hit" + (h.id === state.session ? " active" : ""));
      row.append(el("span", null, h.title), el("small", "dim", h.snippet));
      row.onclick = () => openChat(h.id);
      nav.append(row);
    }
    return;
  }
  const list = q ? state.chats.filter((c) => fuzzyScore(q, c.title) > 0) : state.chats;
  for (const g of groupChats(list, new Date())) {
    nav.append(el("div", "side-label", g.label));
    for (const c of g.chats) nav.append(chatRow(c));
  }
  if (q && !list.length) nav.append(el("div", "dim pad", "No titles match. Press Enter to search inside messages."));
}
function chatRow(c) {
  const row = el("div", "chat-item" + (c.id === state.session ? " active" : ""));
  row.dataset.id = c.id;
  const pin = el("button", "pin" + (c.pinned ? " on" : ""), c.pinned ? "★" : "☆");
  pin.title = c.pinned ? "Unpin" : "Pin to the top";
  pin.onclick = async (e) => { e.stopPropagation(); await api(`/api/session/${c.id}`, { method: "PATCH", body: JSON.stringify({ pinned: !c.pinned }) }); loadChats(); };
  const title = el("span", null, c.title);
  title.title = "Double-click to rename";
  title.ondblclick = (e) => { e.stopPropagation(); renameInline(row, title, c); };
  row.append(title, pin);
  if ((c.source || "").startsWith("api")) { const b = el("small", "badge", (c.key_name || "API").slice(0, 14)); b.title = `Started by an app using the API key "${c.key_name || "?"}"`; row.append(b); }
  const del = el("button", "del", "✕"); del.title = "Delete chat";
  del.onclick = async (e) => { e.stopPropagation(); if (!confirm("Delete this chat?")) return; await api(`/api/session/${c.id}`, { method: "DELETE" }); if (c.id === state.session) newChat(); loadChats(); };
  row.append(del);
  row.onclick = (e) => { if (e.detail > 1) return; openChat(c.id); };   // the 2nd click of a double-click renames
  return row;
}
function renameInline(row, span, c) {
  const input = el("input", "rename"); input.value = c.title;
  span.replaceWith(input); input.focus(); input.select();
  state.renaming = true;
  let done = false;
  const finish = async (keep) => {
    if (done) return; done = true; state.renaming = false;
    const t = input.value.trim();
    if (keep && t && t !== c.title) await api(`/api/session/${c.id}`, { method: "PATCH", body: JSON.stringify({ title: t }) });
    loadChats();
  };
  input.onclick = (e) => e.stopPropagation();
  input.onkeydown = (e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); e.stopPropagation(); };
  input.onblur = () => finish(true);
}
$("#chat-search").addEventListener("input", () => { state.searchHits = null; renderChats(); });
$("#chat-search").addEventListener("keydown", async (e) => {
  if (e.key === "Enter") {
    const q = $("#chat-search").value.trim(); if (!q) return;
    state.searchHits = await (await api(`/api/search?q=${encodeURIComponent(q)}`)).json(); renderChats();
  } else if (e.key === "Escape") { $("#chat-search").value = ""; state.searchHits = null; renderChats(); $("#chat-search").blur(); }
});
function flatChats() { return groupChats(state.chats, new Date()).flatMap((g) => g.chats); }
function stepChat(delta) {
  const list = flatChats(); if (!list.length) return;
  const i = list.findIndex((c) => c.id === state.session);
  const j = i < 0 ? 0 : Math.max(0, Math.min(list.length - 1, i + delta));   // stays put at the ends
  if (list[j].id !== state.session) openChat(list[j].id);
}

// ---------- command palette (Ctrl+K) ----------
function paletteActions() {
  const acts = [
    { label: "New chat", hint: "Alt+N", run: () => newChat() },
    { label: `Plan mode: turn ${$("#plan-mode").checked ? "off" : "on"}`, run: () => { $("#plan-mode").checked = !$("#plan-mode").checked; $("#plan-mode").dispatchEvent(new Event("change")); } },
    { label: "Open Xyro Files", run: () => openFiles() },
    { label: "API keys", run: () => showKeys() },
    { label: "Keyboard shortcuts", hint: "?", run: () => showShortcuts() },
    { label: "Slash commands", run: () => note(SLASH_HELP) },
    { label: "Restart Xyro", run: () => $("#restart").click() },
  ];
  for (const m of state.models) if (m.available && m.id !== state.model) acts.push({ label: `Switch to ${m.display}`, hint: m.command, run: () => { state.model = m.id; localStorage.setItem("xyro.model", m.id); renderModels(); updateHint(); } });
  for (const lv of ["low", "medium", "high", "max"]) acts.push({ label: `Effort: ${lv}`, run: () => { $("#effort").value = lv; localStorage.setItem("xyro.effort", lv); } });
  for (const c of flatChats()) acts.push({ label: c.title, hint: c.pinned ? "★ chat" : "chat", run: () => openChat(c.id) });
  return acts;
}
let paletteSel = 0, paletteShown = [];
function openPalette() {
  $("#palette").hidden = false; $("#palette-input").value = ""; paletteSel = 0; renderPalette(); $("#palette-input").focus();
}
function closePalette() { $("#palette").hidden = true; }
function renderPalette() {
  const q = $("#palette-input").value;
  paletteShown = paletteActions().map((a) => ({ a, s: fuzzyScore(q, a.label) })).filter((x) => x.s > 0)
    .sort((x, y) => y.s - x.s).slice(0, 12).map((x) => x.a);
  paletteSel = Math.min(paletteSel, Math.max(0, paletteShown.length - 1));
  const box = $("#palette-list"); box.replaceChildren();
  paletteShown.forEach((a, i) => {
    const row = el("div", "palette-item" + (i === paletteSel ? " sel" : ""));
    row.append(el("span", null, a.label), el("small", "dim", a.hint || ""));
    row.onmousedown = (e) => { e.preventDefault(); closePalette(); a.run(); };
    box.append(row);
  });
  if (!paletteShown.length) box.append(el("div", "dim pad", "Nothing matches."));
}
$("#palette-input").addEventListener("input", () => { paletteSel = 0; renderPalette(); });
$("#palette-input").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); paletteSel = (paletteSel + (e.key === "ArrowDown" ? 1 : -1) + paletteShown.length) % Math.max(1, paletteShown.length); renderPalette(); }
  else if (e.key === "Enter") { const a = paletteShown[paletteSel]; closePalette(); a?.run(); }
});
$("#palette").addEventListener("mousedown", (e) => { if (e.target.id === "palette") closePalette(); });
function showShortcuts() { note("**Keyboard shortcuts**\n" + SHORTCUTS.map(([k, d]) => `- \`${k}\` — ${d}`).join("\n")); }

// ---------- keyboard shortcuts ----------
document.addEventListener("keydown", (e) => {
  const t = e.target, typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
  const action = matchShortcut(e, typing);
  if (!action) return;
  e.preventDefault();
  if (action === "palette") $("#palette").hidden ? openPalette() : closePalette();
  else if (action === "sidebar") toggleSidebar();
  else if (action === "close") { if (!$("#palette").hidden) closePalette(); else { $("#keys-panel").hidden = true; $("#files-panel").hidden = true; $("#settings-panel").hidden = true; document.body.classList.remove("side-open"); } }
  else if (action === "new") newChat();
  else if (action === "prev") stepChat(-1);
  else if (action === "next") stepChat(1);
  else if (action === "focus") $("#input").focus();
  else if (action === "help") showShortcuts();
});
// ---------- long chats: jump to latest, and to your own earlier messages ----------
$("#messages").addEventListener("scroll", () => {
  const m = $("#messages");
  $("#jump-latest").hidden = m.scrollHeight - m.scrollTop - m.clientHeight < 400;
});
$("#jump-latest").onclick = () => scrollDown(true);
$("#outline-btn").onclick = (e) => {
  e.stopPropagation();
  const box = $("#outline");
  if (!box.hidden) { box.hidden = true; return; }
  box.replaceChildren();
  const mine = [...document.querySelectorAll("#messages .msg.user")];
  if (!mine.length) box.append(el("div", "dim pad", "Your messages will be listed here."));
  mine.forEach((m, i) => {
    const text = (m.querySelector(".bubble")?.textContent || "(files)").trim();
    const row = el("div", "outline-item", `${i + 1}. ${text.slice(0, 90)}${text.length > 90 ? "…" : ""}`);
    row.onclick = () => { box.hidden = true; m.scrollIntoView({ behavior: "smooth", block: "start" }); m.classList.add("flash"); setTimeout(() => m.classList.remove("flash"), 1200); };
    box.append(row);
  });
  box.hidden = false;
};
document.addEventListener("click", (e) => { if (!e.target.closest(".outline-wrap")) $("#outline").hidden = true; });
$("#toggle-side").onclick = (e) => { e.stopPropagation(); toggleSidebar(); };
// Narrow screens: a click anywhere outside the overlaid sidebar closes it.
document.addEventListener("click", (e) => {
  if (document.body.classList.contains("side-open") && !e.target.closest("#sidebar")) document.body.classList.remove("side-open");
});
$("#reveal").onclick = () => state.filesAbs && api("/api/reveal", { method: "POST", body: JSON.stringify({ path: state.filesAbs }) });

function toggleSidebar() {
  if (matchMedia("(max-width: 800px)").matches) document.body.classList.toggle("side-open");
  else { document.body.classList.toggle("side-hidden"); localStorage.setItem("xyro.sidebar", document.body.classList.contains("side-hidden") ? "hidden" : "shown"); }
}
function newChat() {
  document.body.classList.remove("side-open");
  state.session = null; localStorage.removeItem("xyro.session");
  $("#messages").innerHTML = ""; $("#messages").append(welcome);
  $("#todos").hidden = true; $("#plan-mode").checked = false; syncPlan(); loadChats();
  state.ctxUsed = 0; updateCtx();
}
async function openChat(id) {
  document.body.classList.remove("side-open");             // on narrow screens, get the sidebar out of the way
  const s = await (await api(`/api/session/${id}`)).json();
  state.session = id; localStorage.setItem("xyro.session", id);
  const box = $("#messages"); box.innerHTML = "";
  for (const m of s.ui || []) {
    if (m.role === "user") addUser(m.text, m.files || []);
    else { const v = startAssistant(m.model); for (const it of m.items || []) replay(v, it); if (m.checkpoint) undoButton(v, m.checkpoint); }
  }
  renderTodos(s.todos || []); $("#plan-mode").checked = !!s.plan_mode; syncPlan(); loadChats(); scrollDown(true);
  state.ctxUsed = s.ctx_used || 0; updateCtx();
  if (s.running && !state.busy) note("This chat is still working (started elsewhere, or queued). Open it again in a moment to see the reply.");
}
function replay(v, it) {
  if (it.type === "text") { v.text += it.text; v.flush(); }
  else if (it.type === "thinking") v.think(it.text);
  else if (it.type === "tool_start") toolStart(v, it);
  else if (it.type === "tool_end") toolEnd(v, it);
  else if (it.type === "error") v.body.append(el("div", "error", it.text));
  else if (it.type === "mood") moodLine(v, it);
}

// ---------- rendering ----------
const welcome = $("#welcome");
function addUser(text, files) {
  welcome.remove();
  const m = el("div", "msg user"); m.append(el("div", "who", "You"));
  if (text) m.append(el("div", "bubble", text));
  if (files.length) m.append(fileCards(files));
  $("#messages").append(m); scrollDown(true);
}
function startAssistant(modelId) {
  welcome.remove();
  const info = state.models.find((x) => x.id === modelId);
  const name = info ? info.display : "Xyro";
  const m = el("div", "msg assistant"); m.style.setProperty("--mc", modelColor(modelId));
  m.append(el("div", "avatar", name.replace(/^Xyro\s+/, "").charAt(0).toUpperCase() || "X"), el("div", "who", name));
  const body = el("div", "body"); m.append(body); $("#messages").append(m);
  const v = { body, text: "", textEl: null, thinkEl: null, tools: {} };
  v.thought = () => { const s = v.thinkEl?.querySelector("summary"); if (s) s.textContent = "Thought"; };
  v.flush = () => {
    v.thought();
    if (!v.textEl) { v.textEl = el("div"); body.append(v.textEl); }
    v.textEl.replaceChildren(md(v.text));
  };
  v.think = (t) => {
    if (!v.thinkEl) { const d = el("details", "thinking"); d.append(el("summary", null, "Thinking…"), el("div", "body")); body.append(d); v.thinkEl = d; v.textEl = null; }
    v.thinkEl.querySelector(".body").textContent += t;
  };
  v.newTurn = () => { v.text = ""; v.textEl = null; v.thinkEl = null; };
  return v;
}
function argSummary(name, a) {
  const keys = ["path", "command", "summary", "prompt", "query", "url", "zip_path", "source", "name", "image", "task", "agent_type"];
  for (const k of keys) if (a && a[k]) return String(a[k]);
  return a ? JSON.stringify(a) : "";
}
function moodLine(v, ev) {
  v.body.append(el("div", "mood", `💭 ${ev.model} feels ${ev.mood}${ev.why ? ` (${ev.why})` : ""}`));
  v.textEl = null; v.text = "";
  const m = state.models.find((x) => x.display === ev.model);      // the header shows the latest mood
  if (m) { m.mood = ev.mood; if (m.id === state.model) updateHint(); }
}
function toolStart(v, ev) {
  if (ev.name === "feel") { v.tools[ev.id] = "hidden"; return; }   // shown as a mood line instead
  v.thought?.();
  const d = el("details", "tool running"); const sum = el("summary");
  const st = el("span", "tstate"); st.append(el("span", "spinner"));
  sum.append(st, el("span", "tname", ev.name), el("span", "targ", argSummary(ev.name, ev.args)), el("span", "chev", "›"));
  d.append(sum); const pre = el("div", "tout", JSON.stringify(ev.args, null, 2)); d.append(pre);
  v.body.append(d); v.tools[ev.id] = d; v.textEl = null; v.thinkEl = null; v.text = "";   // text after a tool is a new block
}
function toolEnd(v, ev) {
  let d = v.tools[ev.id];
  if (d === "hidden" || ev.name === "feel") return;
  if (!d) { toolStart(v, { id: ev.id, name: ev.name, args: {} }); d = v.tools[ev.id]; }
  const st = d.querySelector(".tstate");
  st.textContent = ev.ok ? "✓" : "✗"; st.className = "tstate " + (ev.ok ? "ok" : "bad");
  d.classList.remove("running");
  if (!ev.ok) d.classList.add("err");
  d.append(el("div", "tout", ev.text));
  if (ev.files && ev.files.length) v.body.append(fileCards(ev.files));
}
function fileURL(p, dl) { return `/file?path=${encodeURIComponent(p)}&t=${encodeURIComponent(window.XYRO_TOKEN)}${dl ? "&download=1" : ""}`; }
function fileCards(paths) {
  const box = el("div", "files");
  for (const p of paths) box.append(fileCard(p));
  return box;
}
function fileCard(p) {
  const card = el("div", "file-card"); const name = p.split(/[\\/]/).pop();
  if (IMG.test(p)) { const i = el("img"); i.src = fileURL(p); i.alt = name; i.loading = "lazy"; card.append(i); }
  else if (VID.test(p)) { const vd = el("video"); vd.src = fileURL(p); vd.controls = true; vd.loop = true; card.append(vd); }
  else if (M3D.test(p)) { const box = el("div", "viewer3d"); card.append(box); view3D(box, fileURL(p), name); }
  const meta = el("div", "meta"); meta.append(el("span", null, name));
  const a = el("a", null, "Download"); a.href = fileURL(p, true); meta.append(a);
  const open = el("a", null, "Show"); open.href = "#"; open.onclick = (e) => { e.preventDefault(); openFiles(p.replace(/[\\/][^\\/]*$/, "")); };
  meta.append(open); card.append(meta);
  return card;
}
function addCopyButtons(root) {
  root.querySelectorAll("pre").forEach((pre) => {
    const b = el("button", "copy", "Copy");
    b.onclick = () => { navigator.clipboard.writeText(pre.querySelector("code")?.innerText ?? pre.innerText); b.textContent = "Copied"; setTimeout(() => (b.textContent = "Copy"), 1200); };
    pre.append(b);
  });
}
function renderTodos(todos) {
  const box = $("#todos"); box.innerHTML = "";
  box.hidden = !todos.length || todos.every((t) => t.status === "completed");
  for (const t of todos) box.append(el("div", t.status, `${t.status === "completed" ? "☑" : t.status === "in_progress" ? "▶" : "☐"} ${t.content}`));
}
function scrollDown(force) {
  const m = $("#messages");
  if (force || m.scrollHeight - m.scrollTop - m.clientHeight < 200) m.scrollTop = m.scrollHeight;
}

// ---------- approvals ----------
function approvalCard(v, ev) {
  const c = el("div", "approval" + (ev.kind === "plan" ? " plan" : "") + (ev.kind === "self_edit" ? " selfedit" : ""));
  c.append(el("h4", null, (ev.kind === "plan" ? "📋 " : ev.kind === "self_edit" ? "🛠️ " : "⚠️ ") + ev.title));
  c.append(ev.kind === "plan" || ev.kind === "skill" ? md(ev.detail) : el("pre", null, ev.detail));
  const row = el("div", "row");
  const yes = el("button", "primary", ev.kind === "plan" ? "Approve plan" : "Approve");
  const always = el("button", null, "Always allow in this chat");
  const no = el("button", null, ev.kind === "plan" ? "Not like this" : "Deny");
  const answer = async (approved, alw) => {
    [yes, always, no].forEach((b) => (b.disabled = true));
    c.classList.add("done");
    await api(`/api/approval/${ev.id}`, { method: "POST", body: JSON.stringify({ approved, always: alw }) });
  };
  yes.onclick = () => answer(true, false); always.onclick = () => answer(true, true); no.onclick = () => answer(false, false);
  row.append(yes); if (!["delete", "plan", "self_edit"].includes(ev.kind)) row.append(always); row.append(no);
  c.append(row); v.body.append(c); v.textEl = null; scrollDown(true);
}

function grantBanner(v, ev) {
  const b = el("div", "grant");
  b.append(el("span", null, `📋 Working under your approved plan${ev.auto ? " (auto)" : ""}: it won't ask again for things inside it.`));
  const end = el("button", "ghost", "End plan");
  end.onclick = async () => {
    end.disabled = true;
    try { await api(`/api/grant/${state.session}/end`, { method: "POST" }); } catch {}
    b.firstChild.textContent = "Plan ended: Xyro asks again before doing things.";
  };
  b.append(end); v.body.append(b); v.textEl = null; scrollDown(true);
}

// ---------- sending ----------
// ---------- slash commands ----------
async function showAgents() {
  let list = null;
  try { const r = await api("/api/agents"); if (r.ok) list = await r.json(); } catch {}
  welcome.remove();
  const d = el("div", "note");
  d.append(el("strong", null, "Agents"));
  const ul = el("ul");
  for (const a of list || []) {
    const li = el("li");
    const extra = (a.model !== "inherit" ? ` (runs on ${a.model})` : "") + (a.source === "claude" ? " (from Claude)" : "");
    li.append(el("code", null, a.name), ` — ${a.description}${extra}`);
    ul.append(li);
  }
  if (!list) ul.append(el("li", null, "Couldn't load the agent list."));
  else if (!list.length) ul.append(el("li", null, "(none)"));
  d.append(ul, el("div", null, "Xyro hands side tasks to these by itself. You can also ask, e.g. \"use the explore agent to find where the shop UI is made\"."));
  $("#messages").append(d); scrollDown(true);
}
function note(markdown) { welcome.remove(); const d = el("div", "note"); d.append(md(markdown)); $("#messages").append(d); scrollDown(true); }
async function ensureSession() {
  if (!state.session) { state.session = [...crypto.getRandomValues(new Uint8Array(6))].map((b) => b.toString(16).padStart(2, "0")).join(""); localStorage.setItem("xyro.session", state.session); }
  return state.session;
}
async function runSlash(cmd) {
  switch (cmd.action) {
    case "model": {
      const m = state.models.find((x) => x.id === cmd.arg);
      if (!m?.available) { note(`${m ? m.display : cmd.arg} isn't available yet.`); return null; }
      state.model = m.id; localStorage.setItem("xyro.model", m.id); renderModels(); note(`Switched to **${m.display}**.`);
      return cmd.rest || null;
    }
    case "plan": $("#plan-mode").checked = !$("#plan-mode").checked; $("#plan-mode").dispatchEvent(new Event("change")); note(`Plan mode **${$("#plan-mode").checked ? "on" : "off"}**.`); return null;
    case "effort": $("#effort").value = cmd.arg; localStorage.setItem("xyro.effort", cmd.arg); note(`Effort: **${cmd.arg}**.`); return null;
    case "compact": if (!state.session) { note("Nothing to shrink yet."); return null; } await send("/compact", { command: "compact" }); return null;
    case "clear": newChat(); return null;
    case "project": {
      const sid = await ensureSession();
      const r = await api(`/api/project/${sid}`, { method: "POST", body: JSON.stringify({ path: cmd.arg }) });
      if (!r.ok) { note(`Couldn't use that folder: ${(await r.json()).detail || r.status}`); return null; }
      const j = await r.json(); note(j.project ? `Working in **${j.project}** for this chat.` : "This chat no longer has a project folder.");
      return null;
    }
    case "undo": {
      const b = [...document.querySelectorAll("button.undo:not([disabled])")].pop();
      if (b) b.click(); else note("Nothing to undo in this chat.");
      return null;
    }
    case "skills": note("**Skills**\n" + (state.skills.map((k) => `- \`/${k.name}\` — ${k.description}`).join("\n") || "(none)")); return null;
    case "agents": showAgents(); return null;
    case "help": note(SLASH_HELP); return null;
    case "design": location.href = "/design"; return null;
    case "auto":
      if (!cmd.rest) { note("Say what to do after `/auto`, for example: `/auto tidy my game's scripts`."); return null; }
      state.autoNext = true; return cmd.rest;
    case "urgent":
      if (!cmd.rest && !state.attachments.length) { note("Say what's urgent after `/urgent`, for example: `/urgent stop, use the other folder`. To just stop, press ■."); return null; }
      state.urgentNext = true; return cmd.rest || "(see attachments)";
    case "skill": return `Use the ${cmd.arg} skill. ${cmd.rest}`.trim();
    default: note(`Unknown command \`/${cmd.arg}\`. Type \`/help\` for the list.`); return null;
  }
}

const URGENT = /^\/urgent\b/i;
async function send(text, opts = {}) {
  text = (text ?? $("#input").value).trim();
  if (state.busy) {
    // Only /urgent gets through while a reply is running: stop it (what it wrote stays), then send.
    if (!URGENT.test(text) || !/\S/.test(text.replace(URGENT, ""))) return;
    $("#input").value = ""; autosize();
    try { await api(`/api/stop/${state.session}`, { method: "POST" }); } catch {}
    for (let i = 0; i < 160 && state.busy; i++) await new Promise((r) => setTimeout(r, 250));
    if (state.busy) { $("#input").value = text; note("Couldn't stop the running reply yet. Press ■, then send again."); return; }
  }
  const files = state.attachments.map((a) => a.path);
  if (!text && !files.length) return;
  if (!opts.command) {
    const cmd = parseSlash(text, state.skills.map((k) => k.name), state.models);
    if (cmd) {
      $("#input").value = ""; autosize();
      const next = await runSlash(cmd);
      if (!next) return;
      text = next;
    }
  }
  $("#input").value = ""; autosize(); state.attachments = []; renderAttachments();
  addUser(text, files);
  const v = startAssistant(state.model);
  const prog = el("div", "progress", ""); v.body.append(prog);
  setBusy(true);
  try {
    const res = await api("/api/chat", { method: "POST", body: JSON.stringify({ session_id: state.session, command: opts.command, message: text, attachments: files, model: state.model, effort: $("#effort").value, plan_mode: $("#plan-mode").checked, auto: !!state.autoNext, urgent: !!state.urgentNext }) });
    state.autoNext = false; state.urgentNext = false;
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    // A queued message gets a small JSON answer; a normal one is a stream of events.
    const j = (res.headers.get("content-type") || "").includes("application/json") ? await res.json() : {};
    if (j.stopped) { v.body.append(el("div", "auto-ok", "■ Stopped.")); return; }
    if (j.queued) {                     // another chat is running: this one starts when it's done
      if (j.session) { state.session = j.session; localStorage.setItem("xyro.session", j.session); }
      state.queueCount = j.position || 1; updateQueueIndicator();
      v.body.append(el("div", "queued-msg", `⏳ Queued (number ${j.position} in line). It starts by itself when the running chat finishes; the reply shows up here.`));
      watchQueued(state.session);
      return;
    }
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf("\n\n")) >= 0) { const line = buf.slice(0, i); buf = buf.slice(i + 2); if (line.startsWith("data: ")) handle(v, prog, JSON.parse(line.slice(6))); }
    }
  } catch (e) { v.body.append(el("div", "error", String(e))); }
  finally { prog.remove(); setBusy(false); loadChats(); refreshStatus(); refreshCtx(); }
}
async function refreshCtx() {
  if (!state.session) return;
  try { const s = await (await api(`/api/session/${state.session}`)).json(); state.ctxUsed = s.ctx_used || 0; updateCtx(); } catch {}
}
// A queued message runs on the server without this page listening: check now and then, and show
// the chat again once its reply is in.
function watchQueued(sid) {
  let started = false, base = null;                        // base: entries in the chat while it waits
  const tick = async () => {
    if (state.session !== sid) return;                     // the owner moved on; the chat list still has it
    let s; try { s = await (await api(`/api/session/${sid}`)).json(); } catch { setTimeout(tick, 4000); return; }
    const n = (s.ui || []).length;
    if (base === null) base = n;
    if (s.running) started = true;
    else if (started || n >= base + 2) { openChat(sid); return; }   // its question and reply are in
    setTimeout(tick, 2500);
  };
  tick();
}
function handle(v, prog, ev) {
  switch (ev.type) {
    case "session": state.session = ev.id; localStorage.setItem("xyro.session", ev.id); break;
    case "status": $("#model-status").textContent = ev.text; refreshStatus(); break;
    case "thinking": v.think(ev.text); break;
    case "text": v.text += ev.text; v.flush(); break;
    case "turn_end": v.newTurn(); break;
    case "mood": moodLine(v, ev); break;
    case "tool_start": toolStart(v, ev); setProg(v, prog, `Running ${ev.name}`); break;
    case "tool_end": if (ev.name === "agent") v.helper = null; toolEnd(v, ev); prog.dataset.base = ""; prog.textContent = ""; break;
    case "progress": setProg(v, prog, ev.text); break;
    case "approval": approvalCard(v, ev); break;
    case "approval_auto": v.body.append(el("div", "auto-ok", ev.by === "plan" ? `✓ allowed by your plan: ${ev.title}`
      : `${ev.approved ? "✓" : "✗"} ${ev.title} (the app's key setting decided)`)); v.textEl = null; break;
    case "grant": grantBanner(v, ev); break;
    case "todos": renderTodos(ev.todos); break;
    case "mode": $("#plan-mode").checked = ev.plan_mode; syncPlan(); break;
    case "loading": setProg(v, prog, `Loading ${ev.model}… ${Math.round(ev.fraction * 100)}%`, ev.elapsed); break;
    case "reading": setProg(v, prog, readingText(ev)); break;
    case "speed": $("#model-status").textContent = `${ev.tps} tokens/s`; setProg(v, prog, `Writing · ${ev.tps} tokens/s`); break;
    case "heartbeat": if (prog.dataset.base) { prog.textContent = `${prog.dataset.base} · ${fmtTime(ev.elapsed)}`; v.body.append(prog); } break;
    case "error": v.body.append(el("div", "error", ev.text)); break;
    case "busy": busyCard(v, ev); break;
    case "question": questionCard(v, ev); break;
    case "checkpoint": undoButton(v, ev); break;
    case "helper": helperEvent(v, ev.event); break;
  }
  scrollDown();
}
function helperEvent(v, ev) {
  if (ev.type === "start" || !v.helper) {
    const d = el("details", "helper");
    const who = ev.agent ? `${ev.agent} agent` : "Helper";
    const on = ev.model ? ` on ${ev.model}` : "";
    const sum = el("summary", null, `🧑‍🔧 ${who}${on}${ev.read_only === false ? "" : " (look only)"}: ${(ev.task || "").slice(0, 90)}`);
    const log = el("div", "helper-log"); const out = el("div", "helper-out");
    d.append(sum, log, out); v.body.append(d); v.helper = { d, log, out, text: "" }; v.textEl = null;
    if (ev.type === "start") return;
  }
  const h = v.helper;
  if (ev.type === "tool_start") h.log.append(el("div", null, `• ${ev.name} ${argSummary(ev.name, ev.args)}`));
  else if (ev.type === "tool_end" && !ev.ok) h.log.append(el("div", "bad", `  ✗ ${ev.text.slice(0, 200)}`));
  else if (ev.type === "text") { h.text += ev.text; h.out.replaceChildren(md(h.text)); }
  else if (ev.type === "turn_end") h.text = "";
  else if (ev.type === "error") h.log.append(el("div", "bad", ev.text));
  scrollDown();
}

function undoButton(v, cp) {
  const n = cp.files.length;
  const b = el("button", "undo", cp.undone ? "Changes undone" : `↶ Undo these changes (${n} ${n === 1 ? "file" : "files"})`);
  b.title = cp.files.join("\n");
  b.disabled = !!cp.undone;
  b.onclick = async () => {
    b.disabled = true;
    const r = await api(`/api/undo/${state.session}/${cp.turn}`, { method: "POST" });
    b.textContent = r.ok ? "Changes undone" : `Couldn't undo: ${await r.text()}`;
    if (!r.ok) b.disabled = false;
  };
  v.body.append(b);
}

function questionCard(v, ev) {
  const c = el("div", "approval question");
  c.append(el("h4", null, "❓ " + ev.question));
  const opts = el("div", "q-options");
  const picked = new Set();
  const send = async (answers, other) => {
    c.querySelectorAll("button, input").forEach((b) => (b.disabled = true));
    c.classList.add("done");
    const said = [...answers, other].filter(Boolean).join(" · ");
    c.append(el("div", "q-said", `You answered: ${said || "(nothing)"}`));
    await api(`/api/answer/${ev.id}`, { method: "POST", body: JSON.stringify({ answers, other }) });
  };
  for (const o of ev.options) {
    const b = el("button", "q-option");
    b.append(el("strong", null, o.label));
    if (o.description) b.append(el("span", null, o.description));
    b.onclick = () => {
      if (!ev.multi) return send([o.label], "");
      picked.has(o.label) ? picked.delete(o.label) : picked.add(o.label);
      b.classList.toggle("picked", picked.has(o.label));
    };
    opts.append(b);
  }
  c.append(opts);
  const row = el("div", "row");
  const other = el("input"); other.placeholder = "Or type your own answer…";
  const go = el("button", "primary", ev.multi ? "Send" : "Send answer");
  go.onclick = () => send([...picked], other.value.trim());
  other.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
  row.append(other, go);
  c.append(row); v.body.append(c); v.textEl = null; scrollDown(true);
}

function busyCard(v, ev) {
  const box = el("div", "error busy");
  box.append(el("div", null, `${ev.model} is busy with “${ev.title}”. Only one model fits in memory, so your message wasn't sent.`));
  const stopBtn = el("button", "danger", "Stop that chat");
  stopBtn.onclick = async () => { await api(`/api/stop/${ev.session}`, { method: "POST" }); stopBtn.disabled = true; stopBtn.textContent = "Stopping… send your message again in a moment"; };
  box.append(stopBtn);
  v.body.append(box);
}

// ---------- progress line (all numbers come from the model server) ----------
const fmtTime = (s) => { s = Math.max(0, Math.round(s)); const m = Math.floor(s / 60); return m ? `${m}:${String(s % 60).padStart(2, "0")}` : `${s}s`; };
function readingText(ev) {
  if (ev.total && ev.cached >= ev.total) return "Using saved instructions";
  const pct = ev.total ? Math.floor((100 * ev.processed) / ev.total) : 0;
  const left = ev.eta_s == null ? "" : ev.eta_s < 60 ? ` · about ${Math.max(1, Math.round(ev.eta_s))} s left` : ` · about ${Math.round(ev.eta_s / 60)} min left`;
  const saved = ev.cached ? ` (${ev.cached.toLocaleString()} from saved instructions)` : "";
  return `Reading your message ${pct}% · ${ev.processed.toLocaleString()} / ${ev.total.toLocaleString()} tokens${saved}${left}`;
}
function setProg(v, prog, text, elapsed) {
  prog.dataset.base = text;
  prog.textContent = elapsed ? `${text} · ${fmtTime(elapsed)}` : text;
  v.body.append(prog);  // keep it at the bottom of the reply
}
function setBusy(b) { state.busy = b; $("#send").hidden = b; $("#stop").hidden = !b; $("#stop").disabled = false; $("#stop").title = "Stop"; }
async function refreshStatus() {
  try { const r = await (await fetch("/api/models")).json(); state.models = r.models; applyStatus(r); } catch {}
  refreshPending();
}
// Approvals from other apps using an API key wait here until you answer (or 10 minutes pass).
async function refreshPending() {
  let list = [];
  try { list = await (await api("/api/pending")).json(); } catch { return; }
  const box = $("#pending"); box.replaceChildren(); box.hidden = !list.length;
  if (!list.length) return;
  box.append(el("div", "pending-head", `⏳ Waiting for you: ${list.length} request${list.length > 1 ? "s" : ""} from apps using your API keys`));
  for (const p of list) {
    const c = el("div", "pending-item");
    c.append(el("strong", null, `${p.key_name}: ${p.title}`), el("pre", null, p.detail.slice(0, 4000)));
    const row = el("div", "row");
    const yes = el("button", "primary", "Approve"), no = el("button", null, "Deny");
    const answer = async (ok) => { yes.disabled = no.disabled = true; await api(`/api/approval/${p.id}`, { method: "POST", body: JSON.stringify({ approved: ok, always: false }) }); refreshPending(); };
    yes.onclick = () => answer(true); no.onclick = () => answer(false);
    row.append(yes, no); c.append(row); box.append(c);
  }
}

// ---------- attachments ----------
async function uploadFiles(fileList) {
  for (const f of fileList) {
    const fd = new FormData(); fd.append("file", f);
    const chip = { name: f.name, path: null }; state.attachments.push(chip); renderAttachments();
    const r = await api("/api/upload", { method: "POST", body: fd });
    if (r.ok) { chip.path = (await r.json()).path; } else { state.attachments = state.attachments.filter((c) => c !== chip); alert(`Upload failed: ${f.name}`); }
    renderAttachments();
  }
}
function renderAttachments() {
  const box = $("#attachments"); box.innerHTML = "";
  for (const a of state.attachments) {
    const c = el("span", "chip", (a.path ? "📄 " : "⏳ ") + a.name);
    const x = el("button", null, "✕"); x.onclick = () => { state.attachments = state.attachments.filter((y) => y !== a); renderAttachments(); };
    c.append(x); box.append(c);
  }
}

// ---------- files panel ----------
async function openFiles(abs) {
  $("#files-panel").hidden = false;
  const r = await (await fetch("/api/models")).json();
  const ws = r.workspace;
  let rel = "";
  if (abs && abs.toLowerCase().startsWith(ws.toLowerCase())) rel = abs.slice(ws.length).replace(/^[\\/]/, "");
  showDir(rel);
}
async function showDir(rel) {
  state.filesPath = rel;
  const r = await api(`/api/files?path=${encodeURIComponent(rel)}`);
  if (!r.ok) return showDir("");
  const d = await r.json();
  state.filesAbs = d.path;
  const crumbs = $("#files-path"); crumbs.innerHTML = "";
  const root = el("a", null, "Xyro Files"); root.onclick = () => showDir(""); crumbs.append(root);
  let acc = "";
  for (const part of (d.rel === "." ? [] : d.rel.split(/[\\/]/))) { acc = acc ? `${acc}/${part}` : part; const p = acc; crumbs.append(" / "); const a = el("a", null, part); a.onclick = () => showDir(p); crumbs.append(a); }
  const list = $("#files-list"); list.innerHTML = "";
  if (!d.items.length) list.append(el("div", "frow", "(empty)"));
  for (const it of d.items) {
    const row = el("div", "frow"); row.append(el("span", null, it.dir ? "📁" : IMG.test(it.name) ? "🖼️" : VID.test(it.name) ? "🎞️" : M3D.test(it.name) ? "🧊" : /\.zip$/i.test(it.name) ? "🗜️" : "📄"), el("span", null, it.name));
    if (!it.dir) row.append(el("span", "size", fmtSize(it.size)));
    row.onclick = () => it.dir ? showDir(it.rel) : $("#file-preview").replaceChildren(fileCard(it.path));
    list.append(row);
  }
}
const fmtSize = (n) => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`;

// ---------- 3D viewer ----------
async function view3D(box, url, name) {
  const THREE = await import("three");
  const { OrbitControls } = await import("three/addons/controls/OrbitControls.js");
  const ext = name.split(".").pop().toLowerCase();
  const loaders = { glb: "GLTFLoader", gltf: "GLTFLoader", obj: "OBJLoader", stl: "STLLoader", ply: "PLYLoader", fbx: "FBXLoader" };
  const mod = await import(`three/addons/loaders/${loaders[ext]}.js`);
  const loader = new mod[loaders[ext]]();
  const scene = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(45, 1, 0.01, 1000);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(devicePixelRatio); renderer.outputColorSpace = THREE.SRGBColorSpace;
  box.append(renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x334, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 2); sun.position.set(3, 5, 4); scene.add(sun);
  const controls = new OrbitControls(cam, renderer.domElement); controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 1.5;
  controls.addEventListener("start", () => (controls.autoRotate = false));
  loader.load(url, (res) => {
    let obj = res.scene || res;
    if (res.isBufferGeometry) { res.computeVertexNormals(); obj = new THREE.Mesh(res, new THREE.MeshStandardMaterial({ color: 0xb8b8c8, vertexColors: !!res.attributes.color })); }
    scene.add(obj);
    const bb = new THREE.Box3().setFromObject(obj), size = bb.getSize(new THREE.Vector3()).length() || 1, c = bb.getCenter(new THREE.Vector3());
    controls.target.copy(c); cam.position.copy(c).add(new THREE.Vector3(size * 0.6, size * 0.45, size * 0.8)); cam.near = size / 100; cam.far = size * 100; cam.updateProjectionMatrix();
  }, undefined, (err) => box.replaceChildren(el("div", "error", `Could not show ${name}: ${err.message || err}`)));
  const resize = () => { const w = box.clientWidth, h = box.clientHeight; renderer.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); };
  new ResizeObserver(resize).observe(box); resize();
  renderer.setAnimationLoop(() => { if (!box.isConnected) { renderer.setAnimationLoop(null); renderer.dispose(); return; } controls.update(); renderer.render(scene, cam); });
}

// ---------- wiring ----------
function autosize() { const t = $("#input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }
function syncPlan() { $("#plan-mode").parentElement.classList.toggle("on", $("#plan-mode").checked); }
$("#input").addEventListener("input", autosize);
$("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
$("#send").onclick = () => send();
$("#stop").onclick = async () => {
  if (!state.session) return;
  const b = $("#stop");
  b.disabled = true; b.title = "Stopping…";                  // show it at once; the server follows within a moment
  $("#model-status").textContent = "Stopping…";
  try { await api(`/api/stop/${state.session}`, { method: "POST" }); } catch {}
};
$("#new-chat").onclick = newChat;
$("#attach").onclick = () => $("#file-input").click();
$("#file-input").onchange = (e) => { uploadFiles([...e.target.files]); e.target.value = ""; };
$("#open-files").onclick = () => { closePanels(); openFiles(); };
function closePanels() { for (const id of ["#files-panel", "#keys-panel", "#settings-panel"]) $(id).hidden = true; clearTimeout(phoneTimer); }
$("#scrim").onclick = closePanels;
$("#open-palette").onclick = (e) => { e.stopPropagation(); openPalette(); };
// Settings → Appearance (kept in this browser; applied in <head> before the page paints)
function syncAppearance() {
  const d = document.documentElement.dataset;
  document.querySelectorAll(".accent-btn").forEach((b) => { b.classList.toggle("active", b.dataset.accent === d.accent); b.setAttribute("aria-checked", b.dataset.accent === d.accent); });
  document.querySelectorAll(".density-btn").forEach((b) => b.classList.toggle("active", b.dataset.density === d.density));
}
document.querySelectorAll(".accent-btn").forEach((b) => (b.onclick = () => { document.documentElement.dataset.accent = b.dataset.accent; localStorage.setItem("xyro.accent", b.dataset.accent); syncAppearance(); }));
document.querySelectorAll(".density-btn").forEach((b) => (b.onclick = () => { document.documentElement.dataset.density = b.dataset.density; localStorage.setItem("xyro.density", b.dataset.density); syncAppearance(); }));
syncAppearance();
// ---------- API keys ----------
const POLICY_TEXT = { deny: "Refuse anything that needs approval", ask: "Ask me on this site", trusted: "Allow writes and commands; ask for deletes" };
async function showKeys() {
  $("#files-panel").hidden = true; $("#settings-panel").hidden = true; $("#keys-panel").hidden = false;
  const list = await (await api("/api/keys")).json();
  const box = $("#key-list"); box.replaceChildren();
  if (!list.length) box.append(el("p", "dim", "No keys yet."));
  for (const k of list) {
    const row = el("div", "key-row");
    const used = k.last_used ? new Date(k.last_used * 1000).toLocaleString() : "never";
    row.append(el("div", null, `${k.name}`), el("code", null, `${k.prefix}…`), el("div", "dim", `last used: ${used}`));
    const sel = el("select");
    for (const [v, label] of Object.entries(POLICY_TEXT)) { const o = el("option", null, label); o.value = v; o.selected = v === k.policy; sel.append(o); }
    sel.onchange = () => api(`/api/keys/${k.id}/policy`, { method: "POST", body: JSON.stringify({ policy: sel.value }) });
    const rev = el("button", "danger", "Revoke");
    rev.onclick = async () => { if (confirm(`Revoke "${k.name}"? Apps using it stop working at once.`)) { await api(`/api/keys/${k.id}/revoke`, { method: "POST" }); showKeys(); } };
    row.append(sel, rev); box.append(row);
  }
}
$("#open-keys").onclick = showKeys;
$("#close-keys").onclick = () => { $("#keys-panel").hidden = true; };

// ---------- settings ----------
async function showSettings() {
  $("#keys-panel").hidden = true; $("#files-panel").hidden = true; $("#settings-panel").hidden = false;
  $("#settings-panel").dataset.loaded = "";
  try { const s = await (await api("/api/settings")).json(); $("#set-personality").checked = !!s.personality; } catch {}
  await showPhone();
  $("#settings-panel").dataset.loaded = "1";
}

// ---------- Settings → Phone (Telegram) ----------
let phoneTimer = null;
function renderPhone(t) {
  $("#tg-setup").hidden = !!t.paired;
  $("#tg-pair").hidden = !(t.configured && !t.paired);
  if (t.configured && !t.paired) $("#tg-pair").textContent = `Now open your bot in Telegram and send:  /start ${t.pair_code}`;
  $("#tg-paired").hidden = !t.paired;
  $("#tg-enabled").checked = !!t.enabled;
  $("#tg-status").textContent = t.paired ? "Connected to your phone ✓" : t.configured ? "Waiting for you to send the code…" : "Not set up yet.";
  clearTimeout(phoneTimer);
  if (t.configured && !t.paired && !$("#settings-panel").hidden) phoneTimer = setTimeout(showPhone, 3000);   // notice the pairing
}
async function showPhone() {
  try { renderPhone(await (await api("/api/telegram")).json()); } catch {}
}
async function phonePost(body) {
  const r = await api("/api/telegram", { method: "POST", body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) { $("#tg-status").textContent = d.detail || "Couldn't save that."; return; }
  renderPhone(d);
}
$("#tg-save").onclick = async () => { const v = $("#tg-token").value.trim(); if (!v) return; await phonePost({ token: v }); $("#tg-token").value = ""; };
$("#tg-enabled").onchange = (e) => phonePost({ enabled: e.target.checked });
$("#tg-unpair").onclick = () => { if (confirm("Unpair your phone? Xyro stops messaging it.")) phonePost({ unpair: true }); };
$("#open-settings").onclick = showSettings;
$("#close-settings").onclick = () => { $("#settings-panel").hidden = true; };
$("#set-personality").onchange = async (e) => {
  const on = e.target.checked;
  $("#settings-status").textContent = "Saving…";
  try {
    const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ personality: on }) });
    if (!r.ok) throw new Error(String(r.status));
  } catch { $("#settings-status").textContent = "Couldn't save that."; e.target.checked = !on; return; }
  try { await loadModels(); updateHint(); } catch {}            // saved either way; the names refresh next time
  $("#settings-status").textContent = on ? "Personality is on: each model is itself now." : "Personality is off: plain Xyro models.";
};
$("#key-create").onclick = async () => {
  const r = await api("/api/keys", { method: "POST", body: JSON.stringify({ name: $("#key-name").value.trim() || "key", policy: $("#key-policy").value }) });
  if (!r.ok) return;
  const { key, record } = await r.json();
  const made = $("#key-made"); made.hidden = false; made.replaceChildren();
  made.append(el("strong", null, `New key "${record.name}". Copy it now: it won't be shown again.`));
  const code = el("code", "key-plain", key); const copy = el("button", null, "Copy");
  copy.onclick = () => { navigator.clipboard.writeText(key); copy.textContent = "Copied"; };
  made.append(code, copy);
  $("#key-name").value = ""; showKeys();
};

$("#rollback").onclick = async () => {
  if (!confirm("Undo Xyro's most recent change to itself?")) return;
  closePanels();
  const r = await (await api("/api/selfedit/rollback", { method: "POST" })).json();
  note(r.message + (r.message.startsWith("Rolled back") ? " Restart Xyro to load the old code." : ""));
};
$("#restart").onclick = async () => {
  if (state.busy && !confirm("A reply is still running. Restart anyway?")) return;
  closePanels();
  note("Restarting Xyro…");
  await api("/api/restart", { method: "POST" });
  const t0 = Date.now();
  const wait = async () => { try { await fetch("/api/models"); location.reload(); } catch { if (Date.now() - t0 < 60000) setTimeout(wait, 1000); } };
  setTimeout(wait, 3000);
};
$("#close-files").onclick = () => { $("#files-panel").hidden = true; };
$("#plan-mode").onchange = async () => { syncPlan(); if (state.session) await api(`/api/plan_mode/${state.session}`, { method: "POST", body: JSON.stringify({ on: $("#plan-mode").checked }) }); };
$("#effort").value = localStorage.getItem("xyro.effort") || "medium";
$("#effort").onchange = () => localStorage.setItem("xyro.effort", $("#effort").value);
document.querySelectorAll(".suggestions button").forEach((b) => (b.onclick = () => send(b.textContent)));
let dragDepth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("#drop-overlay").hidden = false; });
addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("#drop-overlay").hidden = true; } });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => { e.preventDefault(); dragDepth = 0; $("#drop-overlay").hidden = true; if (e.dataTransfer.files.length) uploadFiles([...e.dataTransfer.files]); });
addEventListener("paste", (e) => { const fs = [...(e.clipboardData?.files || [])]; if (fs.length) uploadFiles(fs); });

await loadModels();
await loadChats();
try { state.skills = await (await fetch("/api/skills")).json(); } catch {}
if (state.session) openChat(state.session).catch(newChat);
if (location.hash === "#keys") showKeys();
if (location.hash === "#palette") openPalette();
if (localStorage.getItem("xyro.sidebar") === "hidden") document.body.classList.add("side-hidden");
setInterval(refreshStatus, 5000);
