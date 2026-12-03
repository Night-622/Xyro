// Talks to Xyro's API (docs/api.md) with the owner's key. Runs in the extension host only: the key never
// reaches the chat panel, and it is never put in an error message or a log.
// No vscode import: tested with node --test against a fake server.
import { SseParser, type XyroEvent } from "./sse";

export interface XyroModel {
  id: string;
  display: string;
  command: string;
  greeting: string;
}

export interface ChatBody {
  message: string;
  model?: string;
  session_id?: string;
  project?: string;
  effort?: string;
  plan_mode?: boolean;
}

export class XyroError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

const enc = encodeURIComponent;

/** Xyro only runs on this PC: the API key is never sent anywhere else, whatever the settings say. */
export function isLocalUrl(url: string): boolean {
  try {
    const u = new URL(url);
    return (u.protocol === "http:" || u.protocol === "https:") &&
      ["127.0.0.1", "localhost", "[::1]", "::1"].includes(u.hostname.toLowerCase());
  } catch {
    return false;
  }
}

export class XyroClient {
  readonly base: string;

  constructor(siteUrl: string, private readonly key: string) {
    this.base = siteUrl.replace(/\/+$/, "");
  }

  private async request(path: string, init: { method?: string; body?: unknown; signal?: AbortSignal } = {}) {
    if (!isLocalUrl(this.base)) {
      throw new XyroError(`Xyro's address must be on this PC (127.0.0.1 or localhost), not ${this.base}. Check the "xyro.siteUrl" setting.`);
    }
    let res: Response;
    try {
      res = await fetch(this.base + path, {
        method: init.method ?? "GET",
        headers: { Authorization: `Bearer ${this.key}`, "Content-Type": "application/json" },
        body: init.body === undefined ? undefined : JSON.stringify(init.body),
        signal: init.signal,
      });
    } catch (e: any) {
      if (e?.name === "AbortError") throw e;
      throw new XyroError(`Can't reach Xyro at ${this.base}. Is Xyro running? (Start it with "Start Xyro.bat".)`);
    }
    if (!res.ok) {
      let message = "";
      try {
        const j: any = await res.json();
        message = String(j?.error?.message ?? j?.detail ?? "");
      } catch { /* not JSON */ }
      if (res.status === 401) {
        message = "Xyro didn't accept your API key. Make one on the Xyro site (API keys), then run "
          + "\"Xyro: Set API key\" here.";
      }
      throw new XyroError(message || `Xyro answered ${res.status}.`, res.status);
    }
    return res;
  }

  async models(): Promise<XyroModel[]> {
    const j: any = await (await this.request("/v1/models")).json();
    return (j?.data ?? []).map((m: any) => ({
      id: String(m.id),
      display: String(m.display ?? m.name ?? m.id),
      command: String(m.command ?? ""),
      greeting: String(m.greeting ?? ""),
    }));
  }

  /** Stream one message's reply. Resolves when the stream ends, or quietly when `signal` cancels it. */
  async chat(body: ChatBody, onEvent: (ev: XyroEvent) => void, signal?: AbortSignal): Promise<void> {
    try {
      const res = await this.request("/v1/xyro/chat", { method: "POST", body, signal });
      if (!res.body) return;
      const parser = new SseParser();
      const decoder = new TextDecoder();
      for await (const chunk of res.body as any as AsyncIterable<Uint8Array>) {
        for (const ev of parser.feed(decoder.decode(chunk, { stream: true }))) onEvent(ev);
      }
      for (const ev of parser.feed(decoder.decode())) onEvent(ev);
      for (const ev of parser.end()) onEvent(ev);
    } catch (e: any) {
      if (e?.name === "AbortError" || signal?.aborted) return;
      if (e instanceof XyroError) throw e;
      throw new XyroError(`The connection to Xyro broke: ${e?.message ?? e}`);
    }
  }

  async approve(id: string, approved: boolean): Promise<void> {
    await this.request(`/v1/xyro/approval/${enc(id)}`, { method: "POST", body: { approved } });
  }

  async answer(id: string, answers: string[], other: string): Promise<void> {
    await this.request(`/v1/xyro/answer/${enc(id)}`, { method: "POST", body: { answers, other } });
  }

  async stop(sessionId: string): Promise<void> {
    await this.request(`/v1/xyro/stop/${enc(sessionId)}`, { method: "POST" });
  }

  /** A text file as it was before reply `turn` changed it (from Xyro's undo copy). */
  async original(sessionId: string, turn: number, path: string): Promise<{ existed: boolean; text: string }> {
    const route = `/v1/xyro/original/${enc(sessionId)}/${Number(turn)}?path=${enc(path)}`;
    const j: any = await (await this.request(route)).json();
    return { existed: !!j?.existed, text: String(j?.text ?? "") };
  }

  /** Put back the files one reply changed. Returns the paths restored. */
  async undo(sessionId: string, turn: number): Promise<string[]> {
    const j: any = await (await this.request(`/v1/xyro/undo/${enc(sessionId)}/${Number(turn)}`, { method: "POST" })).json();
    return Array.isArray(j?.restored) ? j.restored.map(String) : [];
  }
}
