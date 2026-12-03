import { test } from "node:test";
import assert from "node:assert/strict";
import { renderMarkdown, escapeHtml } from "../out/markdown.js";

const r = renderMarkdown;

test("escapeHtml", () => {
  assert.equal(escapeHtml(`<a href="x">'&'</a>`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
});

test("raw HTML from the model is shown as text, never as HTML", () => {
  const out = r('<script>alert(1)</script>\n\n<img src=x onerror="alert(1)">');
  assert.ok(!out.includes("<script") && !out.includes("<img"));
  assert.ok(out.includes("&lt;script&gt;") && out.includes("&lt;img"));
});

test("only http, https and mailto links become links", () => {
  assert.ok(r("[ok](https://example.com/a?b=1&c=2)").includes('<a href="https://example.com/a?b=1&amp;c=2">ok</a>'));
  for (const bad of ["javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,x", "vbscript:x", "file:///c:/x"]) {
    const out = r(`[x](${bad})`);
    assert.ok(!out.includes("<a"), bad);
  }
});

test("a link can't break out of its attribute", () => {
  const out = r('[x](https://a.com/"onmouseover="alert(1))');
  assert.ok(!/<a [^>]*onmouseover/.test(out));
});

test("paragraphs, headings, bold, italic, inline code, strike", () => {
  assert.equal(r("Hello **big** *world* `x<y` ~~no~~"),
    "<p>Hello <strong>big</strong> <em>world</em> <code>x&lt;y</code> <del>no</del></p>");
  assert.equal(r("## Title"), "<h2>Title</h2>");
  assert.equal(r("one\ntwo"), "<p>one<br>two</p>");
});

test("formatting marks inside inline code stay literal", () => {
  assert.equal(r("`**a**`"), "<p><code>**a**</code></p>");
});

test("fenced code keeps its text escaped and names its language", () => {
  assert.equal(r("```lua\nif a < b then\n  print('<b>')\nend\n```"),
    '<pre><code class="language-lua">if a &lt; b then\n  print(&#39;&lt;b&gt;&#39;)\nend</code></pre>');
});

test("a fence still being written renders as code", () => {
  assert.equal(r("```\nhalf"), "<pre><code>half</code></pre>");
});

test("a bad language name can't inject attributes", () => {
  assert.ok(!r('```"><script>\nx\n```').includes("<script"));
});

test("lists", () => {
  assert.equal(r("- a\n- **b**"), "<ul><li>a</li><li><strong>b</strong></li></ul>");
  assert.equal(r("1. a\n2. b"), "<ol><li>a</li><li>b</li></ol>");
});

test("quotes and rules", () => {
  assert.equal(r("> hi"), "<blockquote><p>hi</p></blockquote>");
  assert.equal(r("a\n\n---\n\nb"), "<p>a</p><hr><p>b</p>");
});

test("tables", () => {
  assert.equal(r("| a | b |\n|---|---|\n| 1 | <x> |"),
    "<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1</td><td>&lt;x&gt;</td></tr></tbody></table>");
});

test("empty input", () => {
  assert.equal(r(""), "");
});
