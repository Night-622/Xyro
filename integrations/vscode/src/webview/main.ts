// The chat panel (runs inside VS Code's webview). It never sees the API key: everything goes through the
// extension with postMessage. Model text arrives as HTML made by the extension's safe Markdown renderer
// (every character of the model's text escaped, only fixed tags); everything else is set as plain text.

declare function acquireVsCodeApi(): { postMessage(msg: unknown): void };
const vscode = acquireVsCodeApi();

type Item = { kind: string; html?: string; [k: string]: any };
interface Model { id: string; display: string; greeting: string }

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const log = $("log");
const input = $<HTMLTextAreaElement>("input");
const sendBtn = $<HTMLButtonElement>("send");
const stopBtn = $<HTMLButtonElement>("stop");
const modelSel = $<HTMLSelectElement>("model");
let items: Item[] = [];
let models: Model[] = [];
let busy = false;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string | null, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function button(label: string, onClick: () => void, cls?: string): HTMLButtonElement {
  const b = el("button", cls ?? null, label);
  b.addEventListener("click", onClick);
  return b;
}

/** Markdown the extension already rendered safely. */
function md(html: string | undefined): HTMLDivElement {
  const d = el("div", "md");
  d.innerHTML = html ?? "";
  d.querySelectorAll("pre").forEach((pre) => {
    const copy = button("Copy", () => {
      vscode.postMessage({ type: "copy", text: pre.querySelector("code")?.textContent ?? pre.textContent ?? "" });
      copy.textContent = "Copied";
      setTimeout(() => (copy.textContent = "Copy"), 1200);
    }, "copy");
    pre.append(copy);
  });
  return d;
}

const n = (k: number, one: string, many: string) => `${k} ${k === 1 ? one : many}`;

function render(it: Item, index: number): HTMLElement {
  switch (it.kind) {
    case "user": {
      const m = el("div", "msg user");
      m.append(el("div", "who", "You"), el("div", "bubble", it.text));
      return m;
    }
    case "who": return el("div", "who model", it.name);
    case "note": { const d = el("div", "note"); d.append(md(it.html)); return d; }
    case "text": return md(it.html);
    case "thinking": {
      const d = el("details", "thinking");
      d.append(el("summary", null, "Thinking…"), el("div", "body", it.text));
      return d;
    }
    case "tool": {
      const d = el("details", "tool" + (it.status === "failed" ? " err" : ""));
      const sum = el("summary");
      sum.append(el("span", it.status === "running" ? "spinner" : "mark", it.status === "running" ? "" : it.status === "ok" ? "✓" : "✗"),
        el("span", "tname", it.name), el("span", "targ", it.summary));
      d.append(sum, el("pre", "tout", it.args));
      if (it.output) d.append(el("pre", "tout", it.output));
      const row = el("div", "tool-actions");
      if (it.canDiff) row.append(button("View diff", () => vscode.postMessage({ type: "diff", index }), "small"));
      for (const f of it.files ?? []) {
        row.append(button(`Open ${String(f).split(/[\\/]/).pop()}`, () => vscode.postMessage({ type: "openFile", path: f }), "small secondary"));
      }
      if (row.childElementCount) {
        const wrap = el("div");
        wrap.append(d, row);
        return wrap;
      }
      return d;
    }
    case "approval": {
      const c = el("div", "card approval" + (it.state !== "waiting" ? " done" : ""));
      c.append(el("h4", null, "⚠️ " + it.title));
      c.append(it.html !== undefined ? md(it.html) : el("pre", null, it.detail));
      if (it.state === "waiting" && it.siteOnly) {
        c.append(el("p", "dim", "Only you can approve this, on the Xyro site (Waiting for you). It waits there for 10 minutes."));
      } else if (it.state === "waiting") {
        const row = el("div", "row");
        row.append(button("Approve", () => vscode.postMessage({ type: "approve", id: it.id, approved: true })),
          button("Deny", () => vscode.postMessage({ type: "approve", id: it.id, approved: false }), "secondary"));
        c.append(row);
      } else {
        c.append(el("div", "dim", it.state === "sending" ? "Sending your answer…" : it.state === "approved" ? "✓ Approved" : "✗ Denied"));
      }
      return c;
    }
    case "auto":
      return el("div", "auto dim", it.approved
        ? `✓ Allowed by your key's setting: ${it.title}`
        : `✗ Not allowed by your key's setting: ${it.title}. You can change what this key may do on the Xyro site (API keys).`);
    case "question": {
      const c = el("div", "card question" + (it.answered !== null ? " done" : ""));
      c.append(el("h4", null, "❓ " + it.question));
      if (it.answered !== null) {
        c.append(el("div", "q-said", `You answered: ${it.answered}`));
        return c;
      }
      const picked = new Set<string>();
      const disabled = !!it.sending;
      const send = (answers: string[], other: string) => vscode.postMessage({ type: "answer", id: it.id, answers, other });
      const opts = el("div", "q-options");
      for (const o of it.options ?? []) {
        const b = el("button", "q-option secondary");
        b.append(el("strong", null, String(o.label)));
        if (o.description) b.append(el("span", null, String(o.description)));
        b.disabled = disabled;
        b.addEventListener("click", () => {
          if (!it.multi) return send([String(o.label)], "");
          picked.has(o.label) ? picked.delete(o.label) : picked.add(o.label);
          b.classList.toggle("picked", picked.has(o.label));
        });
        opts.append(b);
      }
      const row = el("div", "row");
      const other = el("input");
      other.placeholder = "Or type your own answer…";
      other.disabled = disabled;
      const go = button(it.multi ? "Send" : "Send answer", () => send([...picked], other.value.trim()));
      go.disabled = disabled;
      other.addEventListener("keydown", (e) => { if (e.key === "Enter") go.click(); });
      row.append(other, go);
      c.append(opts, row);
      return c;
    }
    case "mood": return el("div", "mood", it.text);
    case "error": return el("div", "error", it.text);
    case "busy":
      return el("div", "error", `${it.model} is busy with “${it.title}”. Only one model fits in memory, so your message wasn't sent. Try again when it's done.`);
    case "checkpoint": {
      const count = n(it.files.length, "file", "files");
      const label = it.state === "working" ? "Undoing…" : it.state === "undone" ? "Changes undone"
        : `↶ Undo these changes (${count})`;
      const wrap = el("div", "undo-row");
      const b = button(label, () => vscode.postMessage({ type: "undo", turn: it.turn }), "undo secondary");
      b.title = it.files.join("\n");
      b.disabled = it.state === "working" || it.state === "undone";
      wrap.append(b);
      if (it.state === "failed") wrap.append(el("div", "error", `Couldn't undo: ${it.error}`));
      return wrap;
    }
    case "helper": {
      const d = el("details", "helper");
      d.append(el("summary", null, it.title));
      const l = el("div", "helper-log");
      for (const line of it.log ?? []) l.append(el("div", null, line));
      d.append(l, md(it.html));
      return d;
    }
    default:
      return el("div");
  }
}

function keepOpen(old: Element | undefined, fresh: HTMLElement): void {
  const was = old?.matches("details") ? old : old?.querySelector("details");
  const now = fresh.matches("details") ? fresh : fresh.querySelector("details");
  if (was && now && (was as HTMLDetailsElement).open) (now as HTMLDetailsElement).open = true;
}

function nearBottom(): boolean {
  return log.scrollHeight - log.scrollTop - log.clientHeight < 120;
}

function applyState(m: any): void {
  const stick = nearBottom();
  if (m.reset) { log.replaceChildren(); items = []; }
  for (const { index, item } of m.changes as { index: number; item: Item }[]) {
    const fresh = render(item, index);
    const old = log.children[index];
    if (old) { keepOpen(old, fresh); old.replaceWith(fresh); } else log.append(fresh);
    items[index] = item;
  }
  while (log.children.length > m.length) log.lastElementChild?.remove();
  items.length = m.length;
  $("progress").textContent = m.progress || "";
  setBusy(!!m.busy);
  renderTodos(m.todos || []);
  $("welcome").hidden = items.length > 0;
  if (stick) log.scrollTop = log.scrollHeight;
}

function renderTodos(todos: { content: string; status: string }[]): void {
  const box = $("todos");
  box.replaceChildren();
  box.hidden = !todos.length || todos.every((t) => t.status === "completed");
  for (const t of todos) {
    box.append(el("div", t.status, `${t.status === "completed" ? "☑" : t.status === "in_progress" ? "▶" : "☐"} ${t.content}`));
  }
}

function setBusy(b: boolean): void {
  busy = b;
  sendBtn.hidden = b;
  stopBtn.hidden = !b;
  stopBtn.disabled = false;
  stopBtn.textContent = "Stop";
}

function renderModels(selected: string): void {
  modelSel.replaceChildren();
  for (const m of models) {
    const o = el("option", null, m.display);
    o.value = m.id;
    modelSel.append(o);
  }
  if (selected) modelSel.value = selected;
  const cur = models.find((m) => m.id === modelSel.value);
  $("welcome-title").textContent = cur ? cur.display : "Xyro";
  $("welcome-text").textContent = cur?.greeting || "Ask me anything about the folder you have open.";
}

function send(): void {
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = "";
  vscode.postMessage({ type: "send", text });
}

window.addEventListener("message", (e: MessageEvent) => {
  const m = e.data;
  if (!m || typeof m !== "object") return;
  if (m.type === "state") applyState(m);
  else if (m.type === "models") {
    models = Array.isArray(m.models) ? m.models : [];
    renderModels(m.selected);
    $("state").textContent = m.error || "";
  } else if (m.type === "setInput") {
    input.value = m.append && input.value.trim() ? `${input.value.replace(/\s+$/, "")}\n\n${m.text}` : m.text;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  } else if (m.type === "hasKey") {
    $("set-key").hidden = !!m.value;
  }
});

sendBtn.addEventListener("click", send);
stopBtn.addEventListener("click", () => {
  stopBtn.disabled = true;
  stopBtn.textContent = "Stopping…";
  vscode.postMessage({ type: "stop" });
});
$("new").addEventListener("click", () => vscode.postMessage({ type: "newChat" }));
$("set-key").addEventListener("click", () => vscode.postMessage({ type: "setKey" }));
modelSel.addEventListener("change", () => {
  vscode.postMessage({ type: "pickModel", id: modelSel.value });
  renderModels(modelSel.value);
});
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
});
log.addEventListener("click", (e) => {
  const a = (e.target as HTMLElement).closest("a");
  if (a) {
    e.preventDefault();
    vscode.postMessage({ type: "openLink", href: a.getAttribute("href") });
  }
});
vscode.postMessage({ type: "ready" });
