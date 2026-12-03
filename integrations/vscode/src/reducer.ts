// Xyro's stream events -> what the chat panel shows. Same wording and behaviour as the site (web/app.js).
// Events starting with "x_" come from the extension itself (sending, snapshots, undo results...).
// No vscode import: unit-tested with node --test.
import { renderMarkdown } from "./markdown";
import { diffTarget } from "./paths";
import type { XyroEvent } from "./sse";

// Kinds an API key may approve (xyro/runner.py TRUSTED_KINDS); the rest only on the site.
const TRUSTED_KINDS = new Set(["write", "command", "mcp", "skill"]);

interface Base { rev: number }
export type Item = Base & (
  | { kind: "user"; text: string }
  | { kind: "who"; name: string }
  | { kind: "note"; text: string }
  | { kind: "text"; text: string }
  | { kind: "thinking"; text: string }
  | { kind: "tool"; id: string; name: string; summary: string; args: string; status: "running" | "ok" | "failed";
      output: string; files: string[];
      diffPath: string | null; diffSession: string | null; diffTurn: number; canDiff: boolean }
  | { kind: "approval"; id: string; title: string; detail: string; approvalKind: string; siteOnly: boolean;
      state: "waiting" | "sending" | "approved" | "denied" }
  | { kind: "auto"; title: string; approved: boolean }
  | { kind: "question"; id: string; question: string; options: { label: string; description?: string }[];
      multi: boolean; answered: string | null; sending: boolean }
  | { kind: "mood"; text: string }
  | { kind: "error"; text: string }
  | { kind: "busy"; model: string; title: string }
  | { kind: "checkpoint"; turn: number; files: string[]; state: "ready" | "working" | "undone" | "failed"; error: string }
  | { kind: "helper"; title: string; log: string[]; text: string }
);

export interface Todo { content: string; status: string }

export interface ChatState {
  items: Item[];
  busy: boolean;
  progress: string;
  progressBase: string;
  speed: number | null;
  sessionId: string | null;
  title: string;
  todos: Todo[];
  rev: number;            // bumped on every change; each item keeps the rev it last changed at
  open: boolean;          // the last text/thinking block can still grow
  hidden: string[];       // tool ids not shown (the feel tool: its mood line shows instead)
  project: string | null; // the open folder: files Xyro changes there get a diff
  turn: number;           // this reply's number (from the session event)
}

export function initialState(project: string | null = null): ChatState {
  return { items: [], busy: false, progress: "", progressBase: "", speed: null, sessionId: null, title: "",
           todos: [], rev: 0, open: false, hidden: [], project, turn: 0 };
}

export const fmtTime = (secs: number): string => {
  const s = Math.max(0, Math.round(secs));
  const m = Math.floor(s / 60);
  return m ? `${m}:${String(s % 60).padStart(2, "0")}` : `${s}s`;
};

const num = (n: number) => Number(n || 0).toLocaleString("en-US");

export function readingText(ev: { processed: number; total: number; cached?: number; eta_s?: number | null }): string {
  const cached = ev.cached ?? 0;
  if (ev.total && cached >= ev.total) return "Using saved instructions";
  const pct = ev.total ? Math.floor((100 * ev.processed) / ev.total) : 0;
  const left = ev.eta_s == null ? "" : ev.eta_s < 60 ? ` · about ${Math.max(1, Math.round(ev.eta_s))} s left`
    : ` · about ${Math.round(ev.eta_s / 60)} min left`;
  const saved = cached ? ` (${num(cached)} from saved instructions)` : "";
  return `Reading your message ${pct}% · ${num(ev.processed)} / ${num(ev.total)} tokens${saved}${left}`;
}

export function argSummary(args: any): string {
  for (const k of ["path", "command", "prompt", "query", "url", "zip_path", "source", "name", "image", "pattern"]) {
    if (args && args[k]) return String(args[k]);
  }
  return args && Object.keys(args).length ? JSON.stringify(args) : "";
}

function touch<T extends Item>(s: ChatState, item: T): T {
  item.rev = ++s.rev;
  return item;
}

function add(s: ChatState, item: any): void {
  s.items.push(touch(s, item));
  s.open = false;
}

function setProgress(s: ChatState, text: string, elapsed?: number): void {
  s.progressBase = text;
  s.progress = elapsed ? `${text} · ${fmtTime(elapsed)}` : text;
  s.rev++;
}

function find<K extends Item["kind"]>(s: ChatState, kind: K, pred: (i: Extract<Item, { kind: K }>) => boolean) {
  for (let k = s.items.length - 1; k >= 0; k--) {
    const it = s.items[k];
    if (it.kind === kind && pred(it as Extract<Item, { kind: K }>)) return it as Extract<Item, { kind: K }>;
  }
  return undefined;
}

function grow(s: ChatState, kind: "text" | "thinking", text: string): void {
  const last = s.items[s.items.length - 1];
  if (s.open && last && last.kind === kind) {
    last.text += text;
    touch(s, last);
  } else {
    add(s, { kind, text });
    s.open = true;
  }
}

function helper(s: ChatState, ev: XyroEvent): void {
  let h = s.items[s.items.length - 1];
  if (ev.type === "start" || !h || h.kind !== "helper") {
    const who = ev.agent ? `${ev.agent} agent` : "Helper";
    const on = ev.model ? ` on ${ev.model}` : "";
    const title = `🧑‍🔧 ${who}${on}${ev.read_only === false ? "" : " (look only)"}: ${String(ev.task || "").slice(0, 90)}`;
    add(s, { kind: "helper", title, log: [], text: "" });
    h = s.items[s.items.length - 1];
    if (ev.type === "start") return;
  }
  if (h.kind !== "helper") return;
  if (ev.type === "tool_start") h.log.push(`• ${ev.name} ${argSummary(ev.args)}`.trimEnd());
  else if (ev.type === "tool_end" && !ev.ok) h.log.push(`  ✗ ${String(ev.text || "").slice(0, 200)}`);
  else if (ev.type === "text") h.text += ev.text;
  else if (ev.type === "turn_end") h.text = "";
  else if (ev.type === "error") h.log.push(String(ev.text));
  else return;
  touch(s, h);
}

/** Apply one event. Changes `s` in place and returns it. */
export function reduce(s: ChatState, ev: XyroEvent): ChatState {
  switch (ev.type) {
    // --- from the extension ---
    case "x_user":
      add(s, { kind: "user", text: String(ev.text ?? "") });
      add(s, { kind: "who", name: String(ev.model ?? "Xyro") });
      s.busy = true;
      s.speed = null;
      setProgress(s, "Sending…");
      break;
    case "x_note": add(s, { kind: "note", text: String(ev.text) }); break;
    case "x_error":
      add(s, { kind: "error", text: String(ev.text) });
      s.busy = false;
      setProgress(s, "");
      break;
    case "x_approval_sending": {
      const a = find(s, "approval", (i) => i.id === ev.id);
      if (a && a.state === "waiting") { a.state = "sending"; touch(s, a); }
      break;
    }
    case "x_approval_failed": {
      const a = find(s, "approval", (i) => i.id === ev.id);
      if (a) { a.state = "waiting"; touch(s, a); }
      add(s, { kind: "error", text: String(ev.text) });
      break;
    }
    case "x_answer_sending": {
      const q = find(s, "question", (i) => i.id === ev.id);
      if (q) { q.sending = true; touch(s, q); }
      break;
    }
    case "x_undo_working":
    case "x_undone":
    case "x_undo_failed": {
      const c = find(s, "checkpoint", (i) => i.turn === ev.turn);
      if (!c) break;
      c.state = ev.type === "x_undo_working" ? "working" : ev.type === "x_undone" ? "undone" : "failed";
      c.error = ev.type === "x_undo_failed" ? String(ev.text) : "";
      touch(s, c);
      break;
    }

    // --- from Xyro ---
    case "session":
      s.sessionId = String(ev.id);
      s.title = String(ev.title ?? s.title);
      s.turn = Number(ev.turn ?? 0);
      s.rev++;
      break;
    case "status": setProgress(s, String(ev.text ?? "")); break;
    case "thinking": grow(s, "thinking", String(ev.text ?? "")); break;
    case "text": grow(s, "text", String(ev.text ?? "")); break;
    case "turn_end": s.open = false; break;
    case "mood": {
      const why = ev.why ? ` (${ev.why})` : "";
      add(s, { kind: "mood", text: `💭 ${ev.model} feels ${ev.mood}${why}` });
      break;
    }
    case "tool_start":
      if (ev.name === "feel") { s.hidden.push(String(ev.id)); break; }
      add(s, { kind: "tool", id: String(ev.id), name: String(ev.name), summary: argSummary(ev.args),
               args: JSON.stringify(ev.args ?? {}, null, 2), status: "running", output: "", files: [],
               diffPath: diffTarget(String(ev.name), ev.args, s.project ?? undefined), diffSession: s.sessionId,
               diffTurn: s.turn, canDiff: false });
      setProgress(s, `Running ${ev.name}`);
      break;
    case "tool_end": {
      if (s.hidden.includes(String(ev.id)) || ev.name === "feel") break;
      let t = find(s, "tool", (i) => i.id === ev.id);
      if (!t) {
        reduce(s, { type: "tool_start", id: ev.id, name: ev.name, args: {} });
        t = find(s, "tool", (i) => i.id === ev.id)!;
      }
      t.status = ev.ok ? "ok" : "failed";
      t.output = String(ev.text ?? "");
      t.files = Array.isArray(ev.files) ? ev.files.map(String) : [];
      t.canDiff = !!ev.ok && !!t.diffPath;
      touch(s, t);
      s.open = false;
      setProgress(s, "");
      break;
    }
    case "progress": setProgress(s, String(ev.text ?? "")); break;
    case "approval":
      add(s, { kind: "approval", id: String(ev.id), title: String(ev.title ?? ""), detail: String(ev.detail ?? ""),
               approvalKind: String(ev.kind ?? ""), siteOnly: !TRUSTED_KINDS.has(String(ev.kind)), state: "waiting" });
      break;
    case "approval_done": {
      const a = find(s, "approval", (i) => i.id === ev.id);
      if (a) { a.state = ev.approved ? "approved" : "denied"; touch(s, a); }
      break;
    }
    case "approval_auto":
      add(s, { kind: "auto", title: String(ev.title ?? ""), approved: !!ev.approved });
      break;
    case "question":
      add(s, { kind: "question", id: String(ev.id), question: String(ev.question ?? ""),
               options: Array.isArray(ev.options) ? ev.options : [], multi: !!ev.multi, answered: null, sending: false });
      break;
    case "question_done": {
      const q = find(s, "question", (i) => i.id === ev.id);
      if (q) {
        const said = [...(ev.answers ?? []), ev.other].filter(Boolean).join(" · ");
        q.answered = said || "(nothing)";
        q.sending = false;
        touch(s, q);
      }
      break;
    }
    case "todos":
      s.todos = Array.isArray(ev.todos) ? ev.todos : [];
      s.rev++;
      break;
    case "loading":
      setProgress(s, `Loading ${ev.model}… ${Math.round(Number(ev.fraction || 0) * 100)}%`, ev.elapsed);
      break;
    case "reading": setProgress(s, readingText(ev as any)); break;
    case "speed":
      s.speed = Number(ev.tps);
      setProgress(s, `Writing · ${ev.tps} tokens/s`);
      break;
    case "heartbeat":
      if (s.progressBase) { s.progress = `${s.progressBase} · ${fmtTime(Number(ev.elapsed || 0))}`; s.rev++; }
      break;
    case "error": add(s, { kind: "error", text: String(ev.text ?? "") }); break;
    case "busy": add(s, { kind: "busy", model: String(ev.model ?? "Another model"), title: String(ev.title ?? "another chat") }); break;
    case "checkpoint":
      add(s, { kind: "checkpoint", turn: Number(ev.turn), files: (ev.files ?? []).map(String), state: "ready", error: "" });
      break;
    case "helper":
      if (ev.event && typeof ev.event === "object") helper(s, ev.event);
      break;
    case "done":
      s.busy = false;
      s.open = false;
      setProgress(s, "");
      break;
    default:
      break;
  }
  return s;
}

/** Items changed after revision `since`, with their place in the list. */
export function changedSince(s: ChatState, since: number): { index: number; item: Item }[] {
  const out: { index: number; item: Item }[] = [];
  s.items.forEach((item, index) => { if (item.rev > since) out.push({ index, item }); });
  return out;
}

/** What the panel gets for one item: Markdown already turned into safe HTML. */
export function viewItem(item: Item): Item & { html?: string } {
  if (item.kind === "text" || item.kind === "note") return { ...item, html: renderMarkdown(item.text) };
  if (item.kind === "helper") return { ...item, html: renderMarkdown(item.text) };
  if (item.kind === "approval" && (item.approvalKind === "skill" || item.approvalKind === "plan")) {
    return { ...item, html: renderMarkdown(item.detail) };
  }
  return item;
}
