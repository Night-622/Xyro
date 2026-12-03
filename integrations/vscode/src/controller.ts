// One chat in the panel: sends messages, applies Xyro's events, and does what the panel's buttons ask.
// Everything that touches VS Code is behind ControllerHost. No vscode import: tested with node --test.
import type { XyroClient } from "./client";
import { changedSince, initialState, reduce, viewItem, type ChatState, type Item, type Todo } from "./reducer";
import type { XyroEvent } from "./sse";

export interface Persisted {
  sessionId: string | null;
  items: Item[];
  todos: Todo[];
}

export interface ControllerHost {
  post(msg: any): void;                    // to the panel
  persist(data: Persisted): void;          // to the workspace's storage
  busyChanged(busy: boolean, state: ChatState): void;
}

const KEEP_ITEMS = 300;
const NO_KEY = "To start, add your Xyro API key: press Ctrl+Shift+P and run **Xyro: Set API key**. "
  + "(Make a key on the Xyro site, under API keys.)";

export class ChatController {
  state: ChatState;
  private sentRev = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private abort: AbortController | null = null;
  private stopWanted = false;               // Stop pressed before Xyro named the chat
  private wasBusy = false;
  private chat = 0;                         // bumped by New chat: a reply still arriving is ignored

  constructor(private readonly host: ControllerHost, private readonly client: () => XyroClient | null,
              private readonly project: string | null, saved?: Persisted, private readonly throttleMs = 40) {
    this.state = initialState(project);
    if (saved) {
      this.state.sessionId = saved.sessionId ?? null;
      this.state.todos = Array.isArray(saved.todos) ? saved.todos : [];
      this.state.items = (Array.isArray(saved.items) ? saved.items : []).map((it) => ({ ...it, rev: ++this.state.rev }));
    }
  }

  /** Apply one event and schedule a panel update. */
  apply(ev: XyroEvent): void {
    reduce(this.state, ev);
    if (this.state.busy !== this.wasBusy) {
      this.wasBusy = this.state.busy;
      this.host.busyChanged(this.state.busy, this.state);
    }
    if (this.throttleMs <= 0) this.sync();
    else if (!this.timer) this.timer = setTimeout(() => this.sync(), this.throttleMs);
  }

  /** Send the panel what changed since the last update (everything when `full`). */
  sync(full = false): void {
    if (this.timer) { clearTimeout(this.timer); this.timer = null; }
    const since = full ? 0 : this.sentRev;
    const s = this.state;
    this.host.post({
      type: "state", reset: full, length: s.items.length,
      changes: changedSince(s, since).map(({ index, item }) => ({ index, item: viewItem(item) })),
      busy: s.busy, progress: s.progress, todos: s.todos,
    });
    this.sentRev = s.rev;
  }

  save(): void {
    const items = this.state.items.slice(-KEEP_ITEMS).map(({ rev, ...rest }) => rest as Item);
    this.host.persist({ sessionId: this.state.sessionId, items, todos: this.state.todos });
  }

  /** Send a message. False (and the text goes back to the box) when it can't be sent. */
  async send(text: string, model: { id: string; display: string }): Promise<boolean> {
    if (this.state.busy || !text.trim()) return false;
    const client = this.client();
    if (!client) {
      this.apply({ type: "x_note", text: NO_KEY });
      this.sync();
      this.host.post({ type: "setInput", text });
      return false;
    }
    this.apply({ type: "x_user", text, model: model.display });
    const abort = (this.abort = new AbortController());
    const chat = this.chat;
    this.stopWanted = false;
    const apply = (ev: XyroEvent) => {
      if (chat !== this.chat) return;
      this.apply(ev);
      if (this.stopWanted && this.state.sessionId && ev.type === "session") {   // Stop came before the chat's name
        this.stopWanted = false;
        void this.stop();
      }
    };
    try {
      await client.chat({ message: text, model: model.id, session_id: this.state.sessionId ?? undefined,
                          project: this.project ?? undefined }, apply, abort.signal);
      if (this.state.busy) apply({ type: "done" });          // cancelled, or the stream ended early
    } catch (e: any) {
      apply({ type: "x_error", text: String(e?.message ?? e) });
    } finally {
      if (this.abort === abort) this.abort = null;
      this.sync();
      this.save();
    }
    return true;
  }

  async stop(): Promise<void> {
    const sid = this.state.sessionId;
    const client = this.client();
    if (!sid && client && this.state.busy && this.abort) {
      this.stopWanted = true;                   // stop it as soon as Xyro says which chat this is
      return;
    }
    if (sid && client && this.state.busy) {
      try {
        await client.stop(sid);                 // Xyro ends the reply; the stream then finishes by itself
        return;
      } catch { /* can't reach Xyro: just stop listening */ }
    }
    this.abort?.abort();
  }

  async approve(id: string, approved: boolean): Promise<void> {
    const client = this.client();
    if (!client) return;
    this.apply({ type: "x_approval_sending", id });
    try {
      await client.approve(id, approved);
    } catch (e: any) {
      this.apply({ type: "x_approval_failed", id, text: String(e?.message ?? e) });
    }
  }

  async answer(id: string, answers: string[], other: string): Promise<void> {
    const client = this.client();
    if (!client) return;
    this.apply({ type: "x_answer_sending", id });
    try {
      await client.answer(id, answers, other);
    } catch (e: any) {
      this.apply({ type: "x_error", text: String(e?.message ?? e) });
    }
  }

  async undo(turn: number): Promise<void> {
    const client = this.client();
    const sid = this.state.sessionId;
    if (!client || !sid) return;
    this.apply({ type: "x_undo_working", turn });
    try {
      const restored = await client.undo(sid, turn);
      this.apply(restored.length ? { type: "x_undone", turn, restored }
        : { type: "x_undo_failed", turn, text: "Nothing to undo: these changes may already be undone." });
    } catch (e: any) {
      this.apply({ type: "x_undo_failed", turn, text: String(e?.message ?? e) });
    }
    this.sync();
    this.save();
  }

  newChat(): void {
    if (this.state.busy) void this.stop();
    this.chat++;
    this.state = initialState(this.project);
    this.sentRev = 0;
    this.wasBusy = false;
    this.host.busyChanged(false, this.state);
    this.save();
    this.sync(true);
  }
}
