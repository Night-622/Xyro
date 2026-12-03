// The chat panel's page. Strict Content-Security-Policy: only the extension's own nonce-tagged script and
// its own stylesheet; nothing remote. No vscode import: tested with node --test.
import { randomBytes } from "crypto";

export function makeNonce(): string {
  return randomBytes(24).toString("base64").replace(/[^A-Za-z0-9]/g, "").padEnd(24, "0");
}

export function panelHtml(o: { nonce: string; cspSource: string; scriptUri: string; styleUri: string }): string {
  const csp = [
    "default-src 'none'",
    `style-src ${o.cspSource}`,
    `img-src ${o.cspSource} data:`,
    `font-src ${o.cspSource}`,
    `script-src 'nonce-${o.nonce}'`,
  ].join("; ");
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="stylesheet" href="${o.styleUri}">
<title>Xyro</title>
</head>
<body>
<header id="top">
  <select id="model" title="Which Xyro answers"></select>
  <span id="state" class="dim"></span>
</header>
<div id="todos" hidden></div>
<main id="log" aria-live="polite"></main>
<div id="welcome">
  <h2 id="welcome-title">Xyro</h2>
  <p id="welcome-text" class="dim"></p>
  <p class="dim small">Xyro works in the folder you have open. Right-click code and choose <b>Ask Xyro</b> to ask about it.</p>
  <button id="set-key" hidden>Set API key</button>
</div>
<div id="progress" class="progress"></div>
<footer id="composer">
  <textarea id="input" rows="3" placeholder="Ask Xyro… (Enter to send, Shift+Enter for a new line)"></textarea>
  <div class="row">
    <button id="new" class="secondary" title="Start a new chat">New chat</button>
    <span class="grow"></span>
    <button id="stop" class="danger" hidden>Stop</button>
    <button id="send">Send</button>
  </div>
</footer>
<script type="module" nonce="${o.nonce}" src="${o.scriptUri}"></script>
</body>
</html>`;
}
