// "Ask Xyro": the code you picked, with where it came from, ready in the message box.
// No vscode import: unit-tested with node --test.

export interface AskInput {
  path: string;          // shown as given (relative to the open folder when it is inside it)
  languageId?: string;
  text?: string;         // the selected text; empty means "the whole file"
  startLine?: number;    // 1-based, inclusive
  endLine?: number;
}

export function askMessage(a: AskInput): string {
  const text = (a.text ?? "").replace(/\s+$/, "");
  if (!text.trim()) return `About the file \`${a.path}\`: `;
  const start = a.startLine ?? 1;
  const end = a.endLine ?? start;
  const where = start === end ? `line ${start}` : `lines ${start}-${end}`;
  const lang = a.languageId && a.languageId !== "plaintext" ? a.languageId : "";
  const longest = Math.max(0, ...(text.match(/`+/g) ?? []).map((m) => m.length));
  const fence = "`".repeat(Math.max(3, longest + 1));
  return `In \`${a.path}\` (${where}):\n${fence}${lang}\n${text}\n${fence}\n\n`;
}

/** A VS Code selection (0-based positions) as 1-based lines. A selection that ends at the very start of a
 * line doesn't include that line. */
export function selectionLines(start: { line: number; character: number }, end: { line: number; character: number }) {
  let last = end.line;
  if (end.character === 0 && end.line > start.line) last -= 1;
  return { startLine: start.line + 1, endLine: last + 1 };
}
