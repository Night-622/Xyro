import { test } from "node:test";
import assert from "node:assert/strict";
import { panelHtml, makeNonce } from "../out/html.js";

const html = panelHtml({ nonce: "abc123", cspSource: "vscode-webview://x", scriptUri: "vscode-webview://x/main.js", styleUri: "vscode-webview://x/panel.css" });
const csp = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(html)[1];

test("the panel's CSP allows only its own nonce-tagged script and local styles", () => {
  assert.match(csp, /default-src 'none'/);
  assert.match(csp, /script-src 'nonce-abc123'(;|$)/);
  assert.ok(!csp.includes("unsafe-inline") && !csp.includes("unsafe-eval"));
  assert.ok(!/https?:/.test(csp));
});

test("the script tag carries the nonce", () => {
  assert.match(html, /<script type="module" nonce="abc123" src="vscode-webview:\/\/x\/main.js"><\/script>/);
  assert.equal((html.match(/<script/g) || []).length, 1);
});

test("no API key or secret placeholder in the page", () => {
  assert.ok(!/xyro_|Bearer|apiKey/i.test(html));
});

test("nonces are long and different each time", () => {
  const a = makeNonce(), b = makeNonce();
  assert.ok(a.length >= 24 && a !== b && /^[A-Za-z0-9]+$/.test(a));
});
