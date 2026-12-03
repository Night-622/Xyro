// The chat controller (what the panel's buttons do) against a tiny fake Xyro on a free port.
import { test } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { XyroClient } from "../out/client.js";
import { ChatController } from "../out/controller.js";

const KEY = "xyro_" + "c".repeat(32);

function fakeXyro(routes) {
  return new Promise((resolve) => {
    const seen = [];
    const server = http.createServer(async (req, res) => {
      let body = "";
      for await (const c of req) body += c;
      seen.push({ url: req.url, body: body ? JSON.parse(body) : null });
      const route = Object.keys(routes).find((r) => req.url.startsWith(r));
      if (!route) { res.writeHead(404); res.end("{}"); return; }
      await routes[route](req, res);
    });
    server.listen(0, "127.0.0.1", () => resolve({ server, seen, url: `http://127.0.0.1:${server.address().port}` }));
  });
}

function sse(res, events) {
  res.writeHead(200, { "content-type": "text/event-stream" });
  res.end(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""));
}

function host() {
  const h = { posts: [], saved: null, busy: [] };
  h.post = (m) => h.posts.push(m);
  h.persist = (d) => { h.saved = d; };
  h.busyChanged = (b) => h.busy.push(b);
  return h;
}

const MODEL = { id: "xyro", display: "Vesper" };

test("sending streams the reply into the panel and remembers the chat", async () => {
  const { server, seen, url } = await fakeXyro({
    "/v1/xyro/chat": (req, res) => sse(res, [{ type: "session", id: "api-1", turn: 1 }, { type: "text", text: "Hi **you**" }, { type: "done" }]),
  });
  try {
    const h = host();
    const c = new ChatController(h, () => new XyroClient(url, KEY), "C:/proj", undefined, 0);
    await c.send("hello", MODEL);
    assert.deepEqual(seen[0].body, { message: "hello", model: "xyro", project: "C:/proj" });
    assert.equal(c.state.sessionId, "api-1");
    assert.equal(c.state.busy, false);
    assert.deepEqual(h.busy, [true, false]);
    const last = h.posts.filter((p) => p.type === "state").at(-1);
    assert.equal(last.length, 3);
    const all = h.posts.flatMap((p) => p.changes ?? []);
    const text = all.filter((ch) => ch.item.kind === "text").at(-1).item;
    assert.equal(text.html, "<p>Hi <strong>you</strong></p>");
    assert.equal(h.saved.sessionId, "api-1");
    await c.send("again", MODEL);
    assert.equal(seen[1].body.session_id, "api-1");              // the same chat continues
  } finally { server.close(); }
});

test("without a key nothing is sent and the panel says how to add one", async () => {
  const h = host();
  const c = new ChatController(h, () => null, null, undefined, 0);
  assert.equal(await c.send("hello", MODEL), false);
  assert.equal(c.state.items.length, 1);
  assert.equal(c.state.items[0].kind, "note");
  assert.match(c.state.items[0].text, /Set API key/);
  assert.ok(h.posts.some((p) => p.type === "setInput" && p.text === "hello"));
});

test("a connection problem shows as an error and ends the run", async () => {
  const h = host();
  const c = new ChatController(h, () => new XyroClient("http://127.0.0.1:9", KEY), null, undefined, 0);
  await c.send("hello", MODEL);
  assert.equal(c.state.busy, false);
  assert.match(c.state.items.at(-1).text, /Can't reach Xyro/);
});

test("approve, answer and undo go to Xyro and update the cards", async () => {
  const { server, seen, url } = await fakeXyro({
    "/v1/xyro/chat": (req, res) => sse(res, [
      { type: "session", id: "api-2", turn: 5 },
      { type: "approval", id: "a1", title: "Run a command", detail: "dir", kind: "command" },
      { type: "question", id: "q1", question: "Colour?", options: [{ label: "Red" }], multi: false },
      { type: "checkpoint", turn: 5, files: ["C:/proj/a.lua"] },
      { type: "done" }]),
    "/v1/xyro/approval/": (req, res) => { res.writeHead(200); res.end('{"ok":true}'); },
    "/v1/xyro/answer/": (req, res) => { res.writeHead(200); res.end('{"ok":true}'); },
    "/v1/xyro/undo/": (req, res) => { res.writeHead(200); res.end('{"restored":["C:/proj/a.lua"]}'); },
  });
  try {
    const c = new ChatController(host(), () => new XyroClient(url, KEY), "C:/proj", undefined, 0);
    await c.send("go", MODEL);
    await c.approve("a1", true);
    assert.equal(c.state.items.find((i) => i.kind === "approval").state, "sending");
    await c.answer("q1", ["Red"], "");
    assert.equal(c.state.items.find((i) => i.kind === "question").sending, true);
    await c.undo(5);
    assert.equal(c.state.items.find((i) => i.kind === "checkpoint").state, "undone");
    assert.deepEqual(seen.slice(1).map((s) => s.url), ["/v1/xyro/approval/a1", "/v1/xyro/answer/q1", "/v1/xyro/undo/api-2/5"]);
  } finally { server.close(); }
});

test("an undo Xyro refuses shows why", async () => {
  const { server, url } = await fakeXyro({
    "/v1/xyro/chat": (req, res) => sse(res, [{ type: "session", id: "api-3", turn: 1 }, { type: "checkpoint", turn: 1, files: ["x"] }, { type: "done" }]),
    "/v1/xyro/undo/": (req, res) => { res.writeHead(409); res.end('{"error":{"message":"Wait for this chat to finish."}}'); },
  });
  try {
    const c = new ChatController(host(), () => new XyroClient(url, KEY), null, undefined, 0);
    await c.send("go", MODEL);
    await c.undo(1);
    const cp = c.state.items.find((i) => i.kind === "checkpoint");
    assert.equal(cp.state, "failed");
    assert.match(cp.error, /Wait for this chat/);
  } finally { server.close(); }
});

test("stop asks Xyro to stop this chat", async () => {
  let release;
  const { server, seen, url } = await fakeXyro({
    "/v1/xyro/chat": (req, res) => {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write(`data: ${JSON.stringify({ type: "session", id: "api-4", turn: 1 })}\n\n`);
      release = () => res.end(`data: ${JSON.stringify({ type: "status", text: "Stopped." })}\n\ndata: {"type":"done"}\n\n`);
    },
    "/v1/xyro/stop/": (req, res) => { res.writeHead(200); res.end('{"ok":true}'); release(); },
  });
  try {
    const c = new ChatController(host(), () => new XyroClient(url, KEY), null, undefined, 0);
    const running = c.send("long job", MODEL);
    while (c.state.sessionId !== "api-4") await new Promise((r) => setTimeout(r, 5));
    await c.stop();
    await running;
    assert.equal(seen.at(-1).url, "/v1/xyro/stop/api-4");
    assert.equal(c.state.busy, false);
  } finally { server.close(); }
});

test("new chat forgets the chat id and clears the panel", async () => {
  const h = host();
  const c = new ChatController(h, () => null, null, { sessionId: "api-old", items: [{ kind: "text", text: "old", rev: 1 }], todos: [] }, 0);
  assert.equal(c.state.sessionId, "api-old");
  assert.equal(c.state.items.length, 1);
  c.newChat();
  assert.equal(c.state.sessionId, null);
  assert.equal(c.state.items.length, 0);
  assert.deepEqual(h.saved, { sessionId: null, items: [], todos: [] });
  assert.equal(h.posts.at(-1).reset, true);
});

test("a full sync sends every item; later syncs only what changed", () => {
  const h = host();
  const c = new ChatController(h, () => null, null, { sessionId: "s", items: [{ kind: "text", text: "a", rev: 1 }, { kind: "note", text: "b", rev: 2 }], todos: [] }, 0);
  c.sync(true);
  assert.equal(h.posts.at(-1).changes.length, 2);
  c.apply({ type: "error", text: "x" });              // throttle 0: posted at once
  assert.deepEqual(h.posts.at(-1).changes.map((ch) => ch.index), [2]);
});

test("restored chats don't look busy and keep at most the last 300 items when saved", async () => {
  const items = Array.from({ length: 350 }, (_, i) => ({ kind: "note", text: String(i), rev: i + 1 }));
  const h = host();
  const c = new ChatController(h, () => null, null, { sessionId: "s", items, todos: [] }, 0);
  assert.equal(c.state.busy, false);
  c.save();
  assert.equal(h.saved.items.length, 300);
  assert.equal(h.saved.items[0].text, "50");
});

test("stop pressed before Xyro names the chat still stops it once the name arrives", async () => {
  let sendSession, release;
  const { server, seen, url } = await fakeXyro({
    "/v1/xyro/chat": (req, res) => {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.write(": waiting for the model\n\n");
      sendSession = () => res.write(`data: ${JSON.stringify({ type: "session", id: "api-9", turn: 1 })}\n\n`);
      release = () => res.end(`data: {"type":"done"}\n\n`);
    },
    "/v1/xyro/stop/": (req, res) => { res.writeHead(200); res.end('{"ok":true}'); release(); },
  });
  try {
    const c = new ChatController(host(), () => new XyroClient(url, KEY), null, undefined, 0);
    const running = c.send("long job", MODEL);
    while (!sendSession) await new Promise((r) => setTimeout(r, 5));
    await c.stop();                                   // no chat id yet
    assert.equal(c.state.busy, true);                 // still listening: the reply is still running in Xyro
    sendSession();
    await running;
    assert.equal(seen.at(-1).url, "/v1/xyro/stop/api-9");
  } finally { server.close(); }
});
