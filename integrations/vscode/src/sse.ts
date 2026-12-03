// Reads Xyro's event stream ("data: {json}" blocks, a blank line after each) as it arrives.
// No vscode import: unit-tested with node --test.

export interface XyroEvent {
  type: string;
  [key: string]: any;
}

export class SseParser {
  private buf = "";
  private data: string[] = [];

  /** Feed the next piece of the stream; returns the events it completed. */
  feed(chunk: string): XyroEvent[] {
    this.buf += chunk;
    const out: XyroEvent[] = [];
    let nl: number;
    while ((nl = this.buf.indexOf("\n")) >= 0) {
      let line = this.buf.slice(0, nl);
      this.buf = this.buf.slice(nl + 1);
      if (line.endsWith("\r")) line = line.slice(0, -1);
      this.line(line, out);
    }
    return out;
  }

  /** The stream ended: finish a last event that had no blank line after it. */
  end(): XyroEvent[] {
    const out: XyroEvent[] = [];
    if (this.buf) {
      this.line(this.buf.endsWith("\r") ? this.buf.slice(0, -1) : this.buf, out);
      this.buf = "";
    }
    this.flush(out);
    return out;
  }

  private line(line: string, out: XyroEvent[]): void {
    if (line === "") {
      this.flush(out);
    } else if (line.startsWith("data:")) {
      this.data.push(line.slice(line.startsWith("data: ") ? 6 : 5));
    }
    // comments (":") and other fields are ignored
  }

  private flush(out: XyroEvent[]): void {
    if (!this.data.length) return;
    const text = this.data.join("\n");
    this.data = [];
    if (text === "[DONE]") return;
    try {
      const ev = JSON.parse(text);
      if (ev && typeof ev === "object" && !Array.isArray(ev) && typeof ev.type === "string") out.push(ev);
    } catch {
      // a broken event is skipped, the rest of the stream still counts
    }
  }
}
