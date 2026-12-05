import { marked } from "/static/vendor/marked.esm.js";
import DOMPurify from "/static/vendor/purify.es.mjs";
import { parseSlash, SLASH_HELP } from "/static/slash.js";
import { groupChats, fuzzyScore, matchShortcut, SHORTCUTS } from "/static/nav.js";

const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const api = (path, opts = {}) => fetch(path, { ...opts, headers: { "x-xyro-token": window.XYRO_TOKEN, ...(opts.body && !(opts.body instanceof FormData) ? { "content-type": "application/json" } : {}), ...(opts.headers || {}) } });
const md = (text) => { const d = el("div", "md"); d.innerHTML = DOMPurify.sanitize(marked.parse(text || "")); addCopyButtons(d); return d; };

const IMG = /\.(png|jpe?g|webp|gif|bmp|svg)$/i, VID = /\.(mp4|webm|mov|m4v|ogv)$/i, M3D = /\.(glb|gltf|obj|stl|ply|fbx)$/i;
const state = { session: localStorage.getItem("xyro.session") || null, model: localStorage.getItem("xyro.model"), models: [], busy: false, attachments: [], filesPath: "", skills: [], chats: [], searchHits: null, queueCount: 0 };

const MODEL_COLORS = { nyx: "#a78bfa", elara: "#2dd4bf", sable: "#f59e0b", vesper: "#6366f1", lumen: "#ec4899" };
function modelInitial(id) { const m = state.models.find(x => x.id === id); return m ? m.display.charAt(0).toUpperCase() : "X"; }
function modelClass(id) { return id.replace(/^xyro(?:[-/]|$)/, "").toLowerCase(); }

async function loadModels() {
  const r = await (await fetch("/api/models")).json();
  state.models = r.models;
  if (!state.model || !r.models.find((m) => m.id === state.model)) state.model = r.default;
  renderModels(r.status);
}
function renderModels(status = {}) {
  const chips = document.querySelectorAll("#modelChips .model-chip");
  chips.forEach(c => {
    const mid = c.dataset.model;
    const m = state.models.find(x => x.id === mid);
    if (!m) return;
    c.classList.toggle("active", m.id === state.model);
    c.disabled = !m.available;
    c.title = `${m.display} (${m.command})${m.media ? " \u00B7 makes images, video, 3D" : ""}${m.vision ? " \u00B7 sees images" : ""}`;
    const dot = c.querySelector(".model-dot");
    const dotCls = !m.available ? "missing" : status.current === m.id ? (status.state === "ready" ? "ready" : status.state === "loading" ? "loading" : "") : "";
    dot.className = "model-dot " + mid + " " + dotCls;
    c.onclick = () => { state.model = m.id; localStorage.setItem("xyro.model", m.id); renderModels(status); updateHeader(); updateInputModel(); updateHint(); };
  });
  updateHint();
  updateHeader();
  updateInputModel();
}
function updateHeader() {
  const m = state.models.find(x => x.id === state.model);
  if (!m) return;
  const badge = $("#modelBadge");
  const dot = $("#badgeDot");
  const name = $("#badgeName");
  if (badge) { badge.querySelector("span:last-child").textContent = m.display; }
  if (dot) dot.className = "model-dot " + modelClass(m.id);
  if (name) name.textContent = m.display;
}
function updateInputModel() {
  const mc = $("#inputModelIndicator");
  if (mc) {
    const m = state.models.find(x => x.id === state.model);
    const cls = m ? modelClass(m.id) : "elara";
    mc.className = "input-model-indicator " + cls;
    mc.textContent = modelInitial(state.model);
  }
}
function updateHint() {
  const m = state.models.find((x) => x.id === state.model); if (!m) return;
  const slow = m.id === "xyro-ultra" ? "Ultra is huge: about 1 minute to load, minutes to read your message, then about 4 s per word. Best for big jobs you can leave running." :
               m.id === "xyro-max" ? "Max streams from disk: slower, but deep." : "";
  $("#inputHint").textContent = [slow, m.media ? "Can make images, video and 3D." : "", m.vision ? "Can see images." : ""].filter(Boolean).join("  ");
}

function updateQueueIndicator() {
  const qi = $("#queue-indicator");
  const qc = $("#queue-count");
  if (state.queueCount > 0) {
    qi.classList.add("visible");
    qc.textContent = state.queueCount;
  } else {
    qi.classList.remove("visible");
  }
}

async function loadChats() {
  try { state.chats = await (await api("/api/sessions")).json(); } catch { return; }
  renderChats();
}
function renderChats() {
  if (state.renaming) return;
  const list = $("#sessionList");
  if (!list) return;
  list.innerHTML = "";
  const q = $("#chat-search") ? $("#chat-search").value.trim() : "";
  if (state.searchHits) {
    list.append(el("div", "section-label", `Messages containing "${q}"`));
    if (!state.searchHits.length) list.append(el("div", "dim pad", "Nothing found."));
    for (const h of state.searchHits) {
      const row = el("div", "session-item hit" + (h.id === state.session ? " active" : ""));
      row.append(el("span", null, h.title), el("small", "dim", h.snippet));
      row.onclick = () => openChat(h.id);
      list.append(row);
    }
    return;
  }
  const items = q ? state.chats.filter((c) => fuzzyScore(q, c.title) > 0) : state.chats;
  for (const g of groupChats(items, new Date())) {
    list.append(el("div", "section-label", g.label));
    for (const c of g.chats) list.append(sessionRow(c));
  }
  if (q && !items.length) list.append(el("div", "dim pad", "No titles match. Press Enter to search inside messages."));
}
function sessionRow(c) {
  const row = el("div", "session-item" + (c.id === state.session ? " active" : ""));
  row.dataset.id = c.id;
  const pin = el("button", "pin" + (c.pinned ? " on" : ""), c.pinned ? "\u2605" : "\u2606");
  pin.title = c.pinned ? "Unpin" : "Pin to the top";
  pin.onclick = async (e) => { e.stopPropagation(); await api(`/api/session/${c.id}`, { method: "PATCH", body: JSON.stringify({ pinned: !c.pinned }) }); loadChats(); };
  const title = el("span", null, c.title);
  title.title = "Double-click to rename";
  title.ondblclick = (e) => { e.stopPropagation(); renameInline(row, title, c); };
  row.append(pin, title);
  if ((c.source || "").startsWith("api")) { const b = el("small", "badge", (c.key_name || "API").slice(0, 14)); b.title = `Started by an app using the API key "${c.key_name || "?"}"`; row.append(b); }
  const del = el("button", "del", "\u2715"); del.title = "Delete chat";
  del.onclick = async (e) => { e.stopPropagation(); if (!confirm("Delete this chat?")) return; await api(`/api/session/${c.id}`, { method: "DELETE" }); if (c.id === state.session) newChat(); loadChats(); };
  row.append(del);
  row.onclick = (e) => { if (e.detail > 1) return; openChat(c.id); };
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
const chatSearchEl = $("#chat-search");
if (chatSearchEl) chatSearchEl.addEventListener("input", () => { state.searchHits = null; renderChats(); });
if (chatSearchEl) chatSearchEl.addEventListener("keydown", async (e) => {
  if (e.key === "Enter") {
    const q = chatSearchEl.value.trim(); if (!q) return;
    state.searchHits = await (await api(`/api/search?q=${encodeURIComponent(q)}`)).json(); renderChats();
  } else if (e.key === "Escape") { chatSearchEl.value = ""; state.searchHits = null; renderChats(); chatSearchEl.blur(); }
});
function flatChats() { return groupChats(state.chats, new Date()).flatMap((g) => g.chats); }
function stepChat(delta) {
  const list = flatChats(); if (!list.length) return;
  const i = list.findIndex((c) => c.id === state.session);
  const j = i < 0 ? 0 : Math.max(0, Math.min(list.length - 1, i + delta));
  if (list[j].id !== state.session) openChat(list[j].id);
}

function paletteActions() {
  const acts = [
    { label: "New chat", hint: "Alt+N", run: () => newChat() },
    { label: `Plan mode: turn ${$("#planModeToggle").checked ? "off" : "on"}`, run: () => { $("#planModeToggle").checked = !$("#planModeToggle").checked; $("#planModeToggle").dispatchEvent(new Event("change")); } },
    { label: "Open Xyro Files", run: () => openFiles() },
    { label: "API keys", run: () => showKeys() },
    { label: "Keyboard shortcuts", hint: "?", run: () => showShortcuts() },
    { label: "Slash commands", run: () => note(SLASH_HELP) },
    { label: "Restart Xyro", run: () => $("#dangerRestart")?.click() },
  ];
  for (const m of state.models) if (m.available && m.id !== state.model) acts.push({ label: `Switch to ${m.display}`, hint: m.command, run: () => { state.model = m.id; localStorage.setItem("xyro.model", m.id); renderModels(); updateHint(); } });
  for (const lv of ["low", "medium", "high", "max"]) acts.push({ label: `Effort: ${lv}`, run: () => { $("#effortSelect").value = lv; localStorage.setItem("xyro.effort", lv); } });
  for (const c of flatChats()) acts.push({ label: c.title, hint: c.pinned ? "\u2605 chat" : "chat", run: () => openChat(c.id) });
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
const paletteInputEl = $("#palette-input");
if (paletteInputEl) paletteInputEl.addEventListener("input", () => { paletteSel = 0; renderPalette(); });
if (paletteInputEl) paletteInputEl.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); paletteSel = (paletteSel + (e.key === "ArrowDown" ? 1 : -1) + paletteShown.length) % Math.max(1, paletteShown.length); renderPalette(); }
  else if (e.key === "Enter") { const a = paletteShown[paletteSel]; closePalette(); a?.run(); }
});
const paletteEl = $("#palette");
if (paletteEl) paletteEl.addEventListener("mousedown", (e) => { if (e.target.id === "palette") closePalette(); });
function showShortcuts() { note("**Keyboard shortcuts**\n" + SHORTCUTS.map(([k, d]) => `- \`${k}\` \u2014 ${d}`).join("\n")); }

document.addEventListener("keydown", (e) => {
  const t = e.target, typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
  const action = matchShortcut(e, typing);
  if (!action) return;
  e.preventDefault();
  if (action === "palette") $("#palette").hidden ? openPalette() : closePalette();
  else if (action === "sidebar") toggleSidebar();
  else if (action === "close") {
    if (!$("#palette").hidden) closePalette();
    else { $("#keys-panel").hidden = true; $("#files-panel").hidden = true; $("#settingsPanel").classList.remove("open"); document.body.classList.remove("side-open"); }
  }
  else if (action === "new") newChat();
  else if (action === "prev") stepChat(-1);
  else if (action === "next") stepChat(1);
  else if (action === "focus") $("#chat-input").focus();
  else if (action === "help") showShortcuts();
});

const chatAreaEl = $("#chatArea");
if (chatAreaEl) chatAreaEl.addEventListener("scroll", () => {
  const m = $("#chatContainer");
  if (!m) return;
  $("#jump-latest").hidden = m.scrollHeight - m.scrollTop - m.clientHeight < 400;
});
const jumpLatestEl = $("#jump-latest");
if (jumpLatestEl) jumpLatestEl.onclick = () => scrollDown(true);
const outlineBtnEl = $("#headerOutline");
if (outlineBtnEl) outlineBtnEl.onclick = (e) => {
  e.stopPropagation();
  const box = $("#outline");
  if (box && !box.hidden) { box.hidden = true; return; }
  if (box) box.replaceChildren();
  const mine = [...document.querySelectorAll("#chatMessages .msg.user")];
  if (!mine.length && box) box.append(el("div", "dim pad", "Your messages will be listed here."));
  mine.forEach((m, i) => {
    const text = (m.querySelector(".bubble")?.textContent || "(files)").trim();
    const row = el("div", "outline-item", `${i + 1}. ${text.slice(0, 90)}${text.length > 90 ? "\u2026" : ""}`);
    row.onclick = () => { if (box) box.hidden = true; m.scrollIntoView({ behavior: "smooth", block: "start" }); m.classList.add("flash"); setTimeout(() => m.classList.remove("flash"), 1200); };
    if (box) box.append(row);
  });
  if (box) box.hidden = false;
};
document.addEventListener("click", (e) => { if (!e.target.closest(".outline-wrap") && $("#outline")) $("#outline").hidden = true; });

function toggleSidebar() {
  if (matchMedia("(max-width: 800px)").matches) document.body.classList.toggle("side-open");
  else {
    const sb = $("#sidebar");
    if (!sb) return;
    const hidden = sb.style.display === "none";
    sb.style.display = hidden ? "" : "none";
    localStorage.setItem("xyro.sidebar", hidden ? "shown" : "hidden");
  }
}
const toggleBtn = $("#toggleSidebar");
if (toggleBtn) toggleBtn.onclick = () => toggleSidebar();
const hamburgerBtn = $("#hamburger");
if (hamburgerBtn) hamburgerBtn.onclick = () => toggleSidebar();
document.addEventListener("click", (e) => {
  if (document.body.classList.contains("side-open") && !e.target.closest("#sidebar")) document.body.classList.remove("side-open");
});

function newChat() {
  document.body.classList.remove("side-open");
  state.session = null; localStorage.removeItem("xyro.session");
  const msgs = $("#chatMessages"); if (msgs) { msgs.innerHTML = ""; msgs.style.display = "none"; }
  const empty = $("#emptyState"); if (empty) empty.hidden = false;
  const todos = $("#todos"); if (todos) todos.hidden = true;
  $("#planModeToggle").checked = false; syncPlan(); loadChats();
}
async function openChat(id) {
  document.body.classList.remove("side-open");
  const s = await (await api(`/api/session/${id}`)).json();
  state.session = id; localStorage.setItem("xyro.session", id);
  const msgs = $("#chatMessages"); msgs.innerHTML = ""; msgs.style.display = "";
  const empty = $("#emptyState"); if (empty) empty.hidden = true;
  for (const m of s.ui || []) {
    if (m.role === "user") addUser(m.text, m.files || []);
    else { const v = startAssistant(m.model); for (const it of m.items || []) replay(v, it); if (m.checkpoint) undoButton(v, m.checkpoint); }
  }
  renderTodos(s.todos || []); $("#planModeToggle").checked = !!s.plan_mode; syncPlan(); loadChats(); scrollDown(true);
}
function replay(v, it) {
  if (it.type === "text") { v.text += it.text; v.flush(); }
  else if (it.type === "thinking") v.think(it.text);
  else if (it.type === "tool_start") toolStart(v, it);
  else if (it.type === "tool_end") toolEnd(v, it);
  else if (it.type === "error") v.body.append(el("div", "error", it.text));
  else if (it.type === "mood") moodLine(v, it);
}

function addUser(text, files) {
  const msgs = $("#chatMessages");
  const m = el("div", "msg user"); m.append(el("div", "who", "You"));
  if (text) m.append(el("div", "bubble", text));
  if (files.length) m.append(fileCards(files));
  msgs.append(m); scrollDown(true);
}
function startAssistant(modelId) {
  const info = state.models.find((x) => x.id === modelId);
  const msgs = $("#chatMessages");
  const m = el("div", "msg assistant"); m.append(el("div", "who", info ? info.display : "Xyro"));
  const body = el("div"); m.append(body); msgs.append(m);
  const v = { body, text: "", textEl: null, thinkEl: null, tools: {} };
  v.flush = () => {
    if (!v.textEl) { v.textEl = el("div"); body.append(v.textEl); }
    v.textEl.replaceChildren(md(v.text));
  };
  v.think = (t) => {
    if (!v.thinkEl) { const d = el("details", "thinking"); d.append(el("summary", null, "Thinking\u2026"), el("div", "body")); body.append(d); v.thinkEl = d; v.textEl = null; }
    v.thinkEl.querySelector(".body").textContent += t;
  };
  v.newTurn = () => { v.text = ""; v.textEl = null; v.thinkEl = null; };
  return v;
}
function argSummary(name, a) {
  const keys = ["path", "command", "prompt", "query", "url", "zip_path", "source", "name", "image"];
  for (const k of keys) if (a && a[k]) return String(a[k]);
  return a ? JSON.stringify(a) : "";
}
function moodLine(v, ev) {
  v.body.append(el("div", "mood", `\u{1F4AD} ${ev.model} feels ${ev.mood}${ev.why ? ` (${ev.why})` : ""}`));
  v.textEl = null; v.text = "";
}
function toolStart(v, ev) {
  if (ev.name === "feel") { v.tools[ev.id] = "hidden"; return; }
  const d = el("details", "tool"); const sum = el("summary");
  sum.append(el("span", "spinner"), el("span", "tname", ev.name), el("span", "targ", argSummary(ev.name, ev.args)));
  d.append(sum); const pre = el("div", "tout", JSON.stringify(ev.args, null, 2)); d.append(pre);
  v.body.append(d); v.tools[ev.id] = d; v.textEl = null; v.thinkEl = null;
}
function toolEnd(v, ev) {
  let d = v.tools[ev.id];
  if (d === "hidden" || ev.name === "feel") return;
  if (!d) { toolStart(v, { id: ev.id, name: ev.name, args: {} }); d = v.tools[ev.id]; }
  d.querySelector(".spinner")?.replaceWith(el("span", null, ev.ok ? "\u2713" : "\u2717"));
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
  for (const t of todos) box.append(el("div", t.status, `${t.status === "completed" ? "\u2611" : t.status === "in_progress" ? "\u25B6" : "\u2610"} ${t.content}`));
}
function scrollDown(force) {
  const m = $("#chatContainer");
  if (m && (force || m.scrollHeight - m.scrollTop - m.clientHeight < 200)) m.scrollTop = m.scrollHeight;
}

function approvalCard(v, ev) {
  const c = el("div", "approval" + (ev.kind === "plan" ? " plan" : "") + (ev.kind === "self_edit" ? " selfedit" : ""));
  c.append(el("h4", null, (ev.kind === "plan" ? "\uD83D\uDCCB " : ev.kind === "self_edit" ? "\uD83D\uDEE0\uFE0F " : "\u26A0\uFE0F ") + ev.title));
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
  b.append(el("span", null, `\uD83D\uDCCB Working under your approved plan${ev.auto ? " (auto)" : ""}: it won't ask again for things inside it.`));
  const end = el("button", "ghost", "End plan");
  end.onclick = async () => {
    end.disabled = true;
    try { await api(`/api/grant/${state.session}/end`, { method: "POST" }); } catch {}
    b.firstChild.textContent = "Plan ended: Xyro asks again before doing things.";
  };
  b.append(end); v.body.append(b); v.textEl = null; scrollDown(true);
}

async function showAgents() {
  let list = null;
  try { const r = await api("/api/agents"); if (r.ok) list = await r.json(); } catch {}
  const msgs = $("#chatMessages");
  const d = el("div", "note");
  d.append(el("strong", null, "Agents"));
  const ul = el("ul");
  for (const a of list || []) {
    const li = el("li");
    const extra = (a.model !== "inherit" ? ` (runs on ${a.model})` : "") + (a.source === "claude" ? " (from Claude)" : "");
    li.append(el("code", null, a.name), ` \u2014 ${a.description}${extra}`);
    ul.append(li);
  }
  if (!list) ul.append(el("li", null, "Couldn't load the agent list."));
  else if (!list.length) ul.append(el("li", null, "(none)"));
  d.append(ul, el("div", null, "Xyro hands side tasks to these by itself. You can also ask, e.g. \"use the explore agent to find where the shop UI is made\"."));
  msgs.append(d); scrollDown(true);
}
function note(markdown) {
  const msgs = $("#chatMessages");
  const empty = $("#emptyState"); if (empty) empty.hidden = true;
  const d = el("div", "note"); d.append(md(markdown)); msgs.append(d); scrollDown(true);
}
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
    case "plan": $("#planModeToggle").checked = !$("#planModeToggle").checked; $("#planModeToggle").dispatchEvent(new Event("change")); note(`Plan mode **${$("#planModeToggle").checked ? "on" : "off"}**.`); return null;
    case "effort": $("#effortSelect").value = cmd.arg; localStorage.setItem("xyro.effort", cmd.arg); note(`Effort: **${cmd.arg}**.`); return null;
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
    case "skills": note("**Skills**\n" + (state.skills.map((k) => `- \`/${k.name}\` \u2014 ${k.description}`).join("\n") || "(none)")); return null;
    case "agents": showAgents(); return null;
    case "help": note(SLASH_HELP); return null;
    case "design": location.href = "/design"; return null;
    case "auto":
      if (!cmd.rest) { note("Say what to do after `/auto`, for example: `/auto tidy my game's scripts`."); return null; }
      state.autoNext = true; return cmd.rest;
    case "skill": return `Use the ${cmd.arg} skill. ${cmd.rest}`.trim();
    default: note(`Unknown command \`/${cmd.arg}\`. Type \`/help\` for the list.`); return null;
  }
}

async function send(text, opts = {}) {
  if (state.busy) return;
  text = (text ?? $("#chat-input").value).trim();
  const files = state.attachments.map((a) => a.path);
  if (!text && !files.length) return;
  if (!opts.command) {
    const cmd = parseSlash(text, state.skills.map((k) => k.name), state.models);
    if (cmd) {
      $("#chat-input").value = ""; autosize();
      const next = await runSlash(cmd);
      if (!next) return;
      text = next;
    }
  }
  $("#chat-input").value = ""; autosize(); state.attachments = []; renderAttachments();
  addUser(text, files);
  const v = startAssistant(state.model);
  const prog = el("div", "progress", ""); v.body.append(prog);
  setBusy(true);
  try {
    const res = await api("/api/chat", { method: "POST", body: JSON.stringify({ session_id: state.session, command: opts.command, message: text, attachments: files, model: state.model, effort: $("#effortSelect").value, plan_mode: $("#planModeToggle").checked, auto: !!state.autoNext, urgent: text.startsWith("/urgent ") || text.trim() === "/urgent" }) });
    state.autoNext = false;
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    const j = await res.json();
    if (j.queued) {
      state.queueCount = j.position || 0;
      updateQueueIndicator();
      v.body.append(el("div", "queued-msg", `\u23F3 Queued (position ${j.position}). Xyro will get to it shortly.`));
      prog.remove();
      setBusy(false);
      loadChats();
      return;
    }
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let i; while ((i = buf.indexOf("\n\n")) >= 0) { const line = buf.slice(0, i); buf = buf.slice(i + 2); if (line.startsWith("data: ")) handle(v, prog, JSON.parse(line.slice(6))); }
    }
  } catch (e) { v.body.append(el("div", "error", String(e))); }
  finally { prog.remove(); state.queueCount = 0; updateQueueIndicator(); setBusy(false); loadChats(); refreshStatus(); }
}
function handle(v, prog, ev) {
  switch (ev.type) {
    case "session": state.session = ev.id; localStorage.setItem("xyro.session", ev.id); break;
    case "status": refreshStatus(); break;
    case "thinking": v.think(ev.text); break;
    case "text": v.text += ev.text; v.flush(); break;
    case "turn_end": v.newTurn(); break;
    case "mood": moodLine(v, ev); break;
    case "tool_start": toolStart(v, ev); setProg(v, prog, `Running ${ev.name}`); break;
    case "tool_end": if (ev.name === "agent") v.helper = null; toolEnd(v, ev); prog.dataset.base = ""; prog.textContent = ""; break;
    case "progress": setProg(v, prog, ev.text); break;
    case "approval": approvalCard(v, ev); break;
    case "approval_auto": v.body.append(el("div", "auto-ok", ev.by === "plan" ? `\u2713 allowed by your plan: ${ev.title}`
      : `${ev.approved ? "\u2713" : "\u2717"} ${ev.title} (the app's key setting decided)`)); v.textEl = null; break;
    case "grant": grantBanner(v, ev); break;
    case "todos": renderTodos(ev.todos); break;
    case "mode": $("#planModeToggle").checked = ev.plan_mode; syncPlan(); break;
    case "loading": setProg(v, prog, `Loading ${ev.model}\u2026 ${Math.round(ev.fraction * 100)}%`, ev.elapsed); break;
    case "reading": setProg(v, prog, readingText(ev)); break;
    case "speed": setProg(v, prog, `Writing \u00B7 ${ev.tps} tokens/s`); break;
    case "heartbeat": if (prog.dataset.base) { prog.textContent = `${prog.dataset.base} \u00B7 ${fmtTime(ev.elapsed)}`; v.body.append(prog); } break;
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
    const sum = el("summary", null, `\uD83E\uDDD1\u200D\uD83D\uDD27 ${who}${on}${ev.read_only === false ? "" : " (look only)"}: ${(ev.task || "").slice(0, 90)}`);
    const log = el("div", "helper-log"); const out = el("div", "helper-out");
    d.append(sum, log, out); v.body.append(d); v.helper = { d, log, out, text: "" };
    if (ev.type === "start") return;
  }
  const h = v.helper;
  if (ev.type === "tool_start") h.log.append(el("div", null, `\u2022 ${ev.name} ${argSummary(ev.name, ev.args)}`));
  else if (ev.type === "tool_end" && !ev.ok) h.log.append(el("div", "bad", `  \u2717 ${ev.text.slice(0, 200)}`));
  else if (ev.type === "text") { h.text += ev.text; h.out.replaceChildren(md(h.text)); }
  else if (ev.type === "turn_end") h.text = "";
  else if (ev.type === "error") h.log.append(el("div", "bad", ev.text));
  scrollDown();
}

function undoButton(v, cp) {
  const n = cp.files.length;
  const b = el("button", "undo", cp.undone ? "Changes undone" : `\u21B6 Undo these changes (${n} ${n === 1 ? "file" : "files"})`);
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
  c.append(el("h4", null, "\u2753 " + ev.question));
  const opts = el("div", "q-options");
  const picked = new Set();
  const send = async (answers, other) => {
    c.querySelectorAll("button, input").forEach((b) => (b.disabled = true));
    c.classList.add("done");
    const said = [...answers, other].filter(Boolean).join(" \u00B7 ");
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
  const other = el("input"); other.placeholder = "Or type your own answer\u2026";
  const go = el("button", "primary", ev.multi ? "Send" : "Send answer");
  go.onclick = () => send([...picked], other.value.trim());
  other.onkeydown = (e) => { if (e.key === "Enter") go.click(); };
  row.append(other, go);
  c.append(row); v.body.append(c); v.textEl = null; scrollDown(true);
}

function busyCard(v, ev) {
  const box = el("div", "error busy");
  box.append(el("div", null, `${ev.model} is busy with "${ev.title}". Only one model fits in memory, so your message wasn't sent.`));
  const stopBtn = el("button", "danger", "Stop that chat");
  stopBtn.onclick = async () => { await api(`/api/stop/${ev.session}`, { method: "POST" }); stopBtn.disabled = true; stopBtn.textContent = "Stopping\u2026 send your message again in a moment"; };
  box.append(stopBtn);
  v.body.append(box);
}

const fmtTime = (s) => { s = Math.max(0, Math.round(s)); const m = Math.floor(s / 60); return m ? `${m}:${String(s % 60).padStart(2, "0")}` : `${s}s`; };
function readingText(ev) {
  if (ev.total && ev.cached >= ev.total) return "Using saved instructions";
  const pct = ev.total ? Math.floor((100 * ev.processed) / ev.total) : 0;
  const left = ev.eta_s == null ? "" : ev.eta_s < 60 ? ` \u00B7 about ${Math.max(1, Math.round(ev.eta_s))} s left` : ` \u00B7 about ${Math.round(ev.eta_s / 60)} min left`;
  const saved = ev.cached ? ` (${ev.cached.toLocaleString()} from saved instructions)` : "";
  return `Reading your message ${pct}% \u00B7 ${ev.processed.toLocaleString()} / ${ev.total.toLocaleString()} tokens${saved}${left}`;
}
function setProg(v, prog, text, elapsed) {
  prog.dataset.base = text;
  prog.textContent = elapsed ? `${text} \u00B7 ${fmtTime(elapsed)}` : text;
  v.body.append(prog);
}
function setBusy(b) {
  state.busy = b;
  const sendBtn = $("#sendBtn");
  if (sendBtn) sendBtn.disabled = b;
}
async function refreshStatus() {
  try { const r = await (await fetch("/api/models")).json(); state.models = r.models; renderModels(r.status); } catch {}
  refreshPending();
}
async function refreshPending() {
  let list = [];
  try { list = await (await api("/api/pending")).json(); } catch { return; }
  const box = $("#pending"); box.replaceChildren(); box.hidden = !list.length;
  if (!list.length) return;
  box.append(el("div", "pending-head", `\u23F3 Waiting for you: ${list.length} request${list.length > 1 ? "s" : ""} from apps using your API keys`));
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
    const c = el("span", "chip", (a.path ? "\uD83D\uDCC4 " : "\u23F3 ") + a.name);
    const x = el("button", null, "\u2715"); x.onclick = () => { state.attachments = state.attachments.filter((y) => y !== a); renderAttachments(); };
    c.append(x); box.append(c);
  }
}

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
    const row = el("div", "frow"); row.append(el("span", null, it.dir ? "\uD83D\uDCC1" : IMG.test(it.name) ? "\uD83D\uDD76\uFE0F" : VID.test(it.name) ? "\uD83C\uDF9E\uFE0F" : M3D.test(it.name) ? "\uD83E\uDDCA" : /\.zip$/i.test(it.name) ? "\uD83D\uDDDC\uFE0F" : "\uD83D\uDCC4"), el("span", null, it.name));
    if (!it.dir) row.append(el("span", "size", fmtSize(it.size)));
    row.onclick = () => it.dir ? showDir(it.rel) : $("#file-preview").replaceChildren(fileCard(it.path));
    list.append(row);
  }
}
const fmtSize = (n) => n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`;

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

function autosize() { const t = $("#chat-input"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 220) + "px"; }
function syncPlan() { $("#planModeToggle").parentElement.classList.toggle("on", $("#planModeToggle").checked); }
const chatInputEl = $("#chat-input");
if (chatInputEl) chatInputEl.addEventListener("input", autosize);
if (chatInputEl) chatInputEl.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
const sendBtnEl = $("#sendBtn");
if (sendBtnEl) sendBtnEl.onclick = () => send();

const stopBtnEl = $("#stop");
if (stopBtnEl) stopBtnEl.onclick = async () => {
  if (!state.session) return;
  stopBtnEl.disabled = true; stopBtnEl.textContent = "Stopping\u2026";
  try { await api(`/api/stop/${state.session}`, { method: "POST" }); } catch {}
};

const newSessionBtn = $("#newSession");
if (newSessionBtn) newSessionBtn.onclick = newChat;

const attachBtn = $("#attach");
if (attachBtn) attachBtn.onclick = () => $("#file-input").click();
const fileInputEl = $("#file-input");
if (fileInputEl) fileInputEl.onchange = (e) => { uploadFiles([...e.target.files]); e.target.value = ""; };

const fileFolderEl = $("#fileFolder");
if (fileFolderEl) fileFolderEl.onclick = () => openFiles();

const POLICY_TEXT = { deny: "Refuse anything that needs approval", ask: "Ask me on this site", trusted: "Allow writes and commands; ask for deletes" };
async function showKeys() {
  $("#keys-panel").hidden = false;
  const list = await (await api("/api/keys")).json();
  const box = $("#key-list"); box.replaceChildren();
  if (!list.length) box.append(el("p", "dim", "No keys yet."));
  for (const k of list) {
    const row = el("div", "key-row");
    const used = k.last_used ? new Date(k.last_used * 1000).toLocaleString() : "never";
    row.append(el("div", null, `${k.name}`), el("code", null, `${k.prefix}\u2026`), el("div", "dim", `last used: ${used}`));
    const sel = el("select");
    for (const [v, label] of Object.entries(POLICY_TEXT)) { const o = el("option", null, label); o.value = v; o.selected = v === k.policy; sel.append(o); }
    sel.onchange = () => api(`/api/keys/${k.id}/policy`, { method: "POST", body: JSON.stringify({ policy: sel.value }) });
    const rev = el("button", "danger", "Revoke");
    rev.onclick = async () => { if (confirm(`Revoke "${k.name}"? Apps using it stop working at once.`)) { await api(`/api/keys/${k.id}/revoke`, { method: "POST" }); showKeys(); } };
    row.append(sel, rev); box.append(row);
  }
}
const openKeysBtn = $("#openKeys");
if (openKeysBtn) openKeysBtn.onclick = showKeys;
const closeKeysBtn = $("#closeKeys");
if (closeKeysBtn) closeKeysBtn.onclick = () => { $("#keys-panel").hidden = true; };

async function showSettings() {
  $("#keys-panel").hidden = true; $("#files-panel").hidden = true; $("#settingsPanel").classList.add("open");
  $("#settingsPanel").dataset.loaded = "";
  try { const s = await (await api("/api/settings")).json(); $("#setPersonality").checked = !!s.personality; } catch {}
  await showPhone();
  $("#settingsPanel").dataset.loaded = "1";
}
const openSettingsBtn = $("#openSettings");
if (openSettingsBtn) openSettingsBtn.onclick = showSettings;
const closeSettingsBtn = $("#closeSettings");
if (closeSettingsBtn) closeSettingsBtn.onclick = () => { $("#settingsPanel").classList.remove("open"); };
const overlayEl = $("#overlay");
if (overlayEl) overlayEl.onclick = () => { $("#settingsPanel").classList.remove("open"); };

let phoneTimer = null;
function renderPhone(t) {
  $("#tg-setup").hidden = !!t.paired;
  $("#tg-pair").hidden = !(t.configured && !t.paired);
  if (t.configured && !t.paired) $("#tg-pair").textContent = `Now open your bot in Telegram and send:  /start ${t.pair_code}`;
  $("#tg-paired").hidden = !t.paired;
  $("#tg-enabled").checked = !!t.enabled;
  $("#tg-status").textContent = t.paired ? "Connected to your phone \u2713" : t.configured ? "Waiting for you to send the code\u2026" : "Not set up yet.";
  clearTimeout(phoneTimer);
  if (t.configured && !t.paired && !$("#settingsPanel").classList.contains("open")) phoneTimer = setTimeout(showPhone, 3000);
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
const tgSaveBtn = $("#tgSave");
if (tgSaveBtn) tgSaveBtn.onclick = async () => { const v = $("#tgToken").value.trim(); if (!v) return; await phonePost({ token: v }); $("#tgToken").value = ""; };
const tgEnabledEl = $("#tgEnabled");
if (tgEnabledEl) tgEnabledEl.onchange = (e) => phonePost({ enabled: e.target.checked });
const tgLongJobEl = $("#tgLongJob");
if (tgLongJobEl) tgLongJobEl.onchange = (e) => phonePost({ long_job: e.target.checked });
const tgUnpairBtn = $("#tgUnpair");
if (tgUnpairBtn) tgUnpairBtn.onclick = () => { if (confirm("Unpair your phone? Xyro stops messaging it.")) phonePost({ unpair: true }); };

const setPersonalityEl = $("#setPersonality");
if (setPersonalityEl) setPersonalityEl.onchange = async (e) => {
  const on = e.target.checked;
  try {
    const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ personality: on }) });
    if (!r.ok) throw new Error(String(r.status));
  } catch { e.target.checked = !on; return; }
  try { await loadModels(); updateHint(); } catch {}
};

const keyCreateBtn = $("#keyCreate");
if (keyCreateBtn) keyCreateBtn.onclick = async () => {
  const r = await api("/api/keys", { method: "POST", body: JSON.stringify({ name: $("#keyName").value.trim() || "key", policy: $("#keyPolicy").value }) });
  if (!r.ok) return;
  const { key, record } = await r.json();
  const made = $("#keyMade"); made.hidden = false; made.replaceChildren();
  made.append(el("strong", null, `New key "${record.name}". Copy it now: it won't be shown again.`));
  const code = el("code", "key-plain", key); const copy = el("button", null, "Copy");
  copy.onclick = () => { navigator.clipboard.writeText(key); copy.textContent = "Copied"; };
  made.append(code, copy);
  $("#keyName").value = ""; showKeys();
};

const dangerRollback = $("#dangerRollback");
if (dangerRollback) dangerRollback.onclick = async () => {
  if (!confirm("Undo Xyro's most recent change to itself?")) return;
  const r = await (await api("/api/selfedit/rollback", { method: "POST" })).json();
  note(r.message + (r.message.startsWith("Rolled back") ? " Restart Xyro to load the old code." : ""));
};
const dangerRestart = $("#dangerRestart");
if (dangerRestart) dangerRestart.onclick = async () => {
  if (state.busy && !confirm("A reply is still running. Restart anyway?")) return;
  note("Restarting Xyro\u2026");
  await api("/api/restart", { method: "POST" });
  const t0 = Date.now();
  const wait = async () => { try { await fetch("/api/models"); location.reload(); } catch { if (Date.now() - t0 < 60000) setTimeout(wait, 1000); } };
  setTimeout(wait, 3000);
};
const dangerClear = $("#dangerClear");
if (dangerClear) dangerClear.onclick = async () => {
  if (!confirm("Clear ALL sessions? This cannot be undone.")) return;
  await api("/api/sessions", { method: "DELETE" });
  newChat();
};

const planModeToggleEl = $("#planModeToggle");
if (planModeToggleEl) planModeToggleEl.onchange = async () => {
  syncPlan();
  if (state.session) await api(`/api/plan_mode/${state.session}`, { method: "POST", body: JSON.stringify({ on: $("#planModeToggle").checked }) });
};

const effortSelectEl = $("#effortSelect");
if (effortSelectEl) {
  effortSelectEl.value = localStorage.getItem("xyro.effort") || "medium";
  effortSelectEl.onchange = () => localStorage.setItem("xyro.effort", $("#effortSelect").value);
}

document.querySelectorAll(".suggestion-chips button").forEach((b) => (b.onclick = () => send(b.textContent)));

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
const savedSidebar = localStorage.getItem("xyro.sidebar");
if (savedSidebar === "hidden") { const sb = $("#sidebar"); if (sb) sb.style.display = "none"; }
setInterval(refreshStatus, 5000);