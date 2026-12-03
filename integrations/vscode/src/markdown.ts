// A small, safe Markdown renderer for the model's replies.
// Safety by construction: every piece of the model's text is HTML-escaped, and the only tags in the output
// are the fixed ones written here. Links are kept only for http(s) and mailto addresses.
// No vscode import: unit-tested with node --test.

const ESC: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ESC[c]);
}

const HOLD = "\u0000";   // marks a piece of finished HTML inside text that is still being formatted

function inline(src: string): string {
  const held: string[] = [];
  const hold = (html: string) => `${HOLD}${held.push(html) - 1}${HOLD}`;
  let s = src;
  // `code` first, so nothing inside it is formatted
  s = s.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (_m, _t, code: string) => {
    const c = code.length > 1 && code.startsWith(" ") && code.endsWith(" ") ? code.slice(1, -1) : code;
    return hold(`<code>${escapeHtml(c)}</code>`);
  });
  // [text](url): only web and mail links; anything else stays as plain text
  s = s.replace(/\[([^\]\n]+)\]\(([^()\s]*(?:\([^()\s]*\)[^()\s]*)*)\)/g, (m, text: string, url: string) => {
    if (!/^(https?:\/\/|mailto:)/i.test(url) || /["'<>\\`]/.test(url)) return m;
    return `${hold(`<a href="${escapeHtml(url)}">`)}${text}${hold("</a>")}`;
  });
  s = escapeHtml(s);
  s = s.replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^\w])__(?=\S)([\s\S]*?\S)__(?!\w)/g, "$1<strong>$2</strong>");
  s = s.replace(/\*(?=[^\s*])([^*]*?[^\s*])\*/g, "<em>$1</em>");
  s = s.replace(/(^|[^\w])_(?=[^\s_])([^_]*?[^\s_])_(?!\w)/g, "$1<em>$2</em>");
  s = s.replace(/~~(?=\S)([\s\S]*?\S)~~/g, "<del>$1</del>");
  return s.replace(new RegExp(`${HOLD}(\\d+)${HOLD}`, "g"), (_m, i: string) => held[Number(i)]);
}

const FENCE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const HEADING = /^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/;
const RULE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/;
const QUOTE = /^ {0,3}> ?/;
const BULLET = /^(\s*)[-*+]\s+(.*)$/;
const NUMBER = /^(\s*)\d{1,9}[.)]\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

function cells(row: string): string[] {
  let r = row.trim();
  if (r.startsWith("|")) r = r.slice(1);
  if (r.endsWith("|")) r = r.slice(0, -1);
  return r.split("|").map((c) => c.trim());
}

function startsBlock(line: string, next: string | undefined): boolean {
  return FENCE.test(line) || HEADING.test(line) || RULE.test(line) || QUOTE.test(line) || BULLET.test(line)
    || NUMBER.test(line) || (line.includes("|") && next !== undefined && TABLE_SEP.test(next) && next.includes("-"));
}

function blocks(lines: string[]): string {
  let out = "";
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    const fence = FENCE.exec(line);
    if (fence) {
      const mark = fence[1];
      const lang = (fence[2].trim().split(/\s+/)[0] || "").replace(/[^A-Za-z0-9_+#.-]/g, "");
      const body: string[] = [];
      i++;
      while (i < lines.length && !new RegExp(`^ {0,3}${mark[0] === "`" ? "`" : "~"}{${mark.length},}\\s*$`).test(lines[i])) {
        body.push(lines[i]);
        i++;
      }
      i++;                                   // the closing fence (or the end, while it is still being written)
      out += `<pre><code${lang ? ` class="language-${lang}"` : ""}>${escapeHtml(body.join("\n"))}</code></pre>`;
      continue;
    }

    const h = HEADING.exec(line);
    if (h) {
      out += `<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`;
      i++;
      continue;
    }

    if (RULE.test(line)) { out += "<hr>"; i++; continue; }

    if (QUOTE.test(line)) {
      const body: string[] = [];
      while (i < lines.length && QUOTE.test(lines[i])) body.push(lines[i++].replace(QUOTE, ""));
      out += `<blockquote>${blocks(body)}</blockquote>`;
      continue;
    }

    if (line.includes("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes("-")) {
      const head = cells(line);
      i += 2;
      let rows = "";
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows += "<tr>" + cells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>";
        i++;
      }
      out += "<table><thead><tr>" + head.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead>"
        + (rows ? `<tbody>${rows}</tbody>` : "") + "</table>";
      continue;
    }

    const bullet = BULLET.exec(line);
    const number = bullet ? null : NUMBER.exec(line);
    if (bullet || number) {
      const re = bullet ? BULLET : NUMBER;
      const indent = (bullet ?? number)![1].length;
      const tag = bullet ? "ul" : "ol";
      let items = "";
      while (i < lines.length) {
        const m = re.exec(lines[i]);
        if (!m || m[1].length !== indent) break;
        const body = [m[2]];
        i++;
        // continuation: more-indented lines (nested lists, wrapped text), blank lines inside the item
        while (i < lines.length) {
          const l = lines[i];
          const lead = l.length - l.trimStart().length;
          if (l.trim() && lead > indent) { body.push(l.slice(Math.min(lead, indent + 2))); i++; continue; }
          if (!l.trim() && i + 1 < lines.length && lines[i + 1].trim()
              && lines[i + 1].length - lines[i + 1].trimStart().length > indent) { body.push(""); i++; continue; }
          break;
        }
        let html = blocks(body);
        const single = /^<p>([\s\S]*)<\/p>$/.exec(html);
        if (single && !single[1].includes("<p>")) html = single[1];
        else html = html.replace(/^<p>([\s\S]*?)<\/p>/, "$1");
        items += `<li>${html}</li>`;
      }
      out += `<${tag}>${items}</${tag}>`;
      continue;
    }

    const para: string[] = [line.trim()];
    i++;
    while (i < lines.length && lines[i].trim() && !startsBlock(lines[i], lines[i + 1])) para.push(lines[i++].trim());
    out += `<p>${para.map(inline).join("<br>")}</p>`;
  }
  return out;
}

export function renderMarkdown(src: string): string {
  return blocks((src || "").replace(/\u0000/g, "").replace(/\r\n?/g, "\n").split("\n"));
}
