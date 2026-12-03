// The API client against a tiny fake Xyro on a free port (never the real site).
import { test } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { XyroClient } from "../out/client.js";

const KEY = "xyro_" + "k".repeat(32);

function fakeXyro(handler) {
  return new Promise((resolve) => {
    const seen = [];
    const server = http.createServer(async (req, res) => {
      let body = "";
      for await (const c of req) body += c;
      seen.push({ method: req.method, url: req.url, auth: req.headers.authorization, body: body ? JSON.parse(body) : null });
      if (req.headers.authorization !== `Bearer ${KEY}`) {
        res.writeHead(401, { "content-type": "application/json" });
        res.end(JSON.stringify({ error: { message: "Missing or invalid Xyro API key.", type: "invalid_api_key" } }));
        return;
      }
      handler(req, res, body);
    });
    server.listen(0, "127.0.0.1", () => resolve({ server, seen, url: `http://127.0.0.1:${server.address().port}` }));
  });
}

test("models come from /v1/models with their names", async () => {
  const { server, url } = await fakeXyro((req, res) => {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ data: [{ id: "xyro", display: "Vesper", command: "/vesper", greeting: "Hi." }] }));
  });
  try {
    const models = await new XyroClient(url, KEY).models();
    assert.deepEqual(models, [{ id: "xyro", display: "Vesper", command: "/vesper", greeting: "Hi." }]);
  } finally { server.close(); }
});

test("the chat stream arrives event by event, even when split mid-line", async () => {
  const { server, seen, url } = await fakeXyro(async (req, res) => {
    res.writeHead(200, { "content-type": "text/event-stream" });
    res.write('data: {"type":"session","id":"api-x"}\n\ndata: {"type":"te');
    await new Promise((r) => setTimeout(r, 20));
    res.write('xt","text":"Hi"}\n\n');
    res.end('data: {"type":"done"}\n\n');
  });
  try {
    const evs = [];
    await new XyroClient(url, KEY).chat({ message: "hello", model: "xyro", project: "C:/p" }, (e) => evs.push(e));
    assert.deepEqual(evs.map((e) => e.type), ["session", "text", "done"]);
    assert.equal(seen[0].url, "/v1/xyro/chat");
    assert.equal(seen[0].body.message, "hello");
    assert.equal(seen[0].auth, `Bearer ${KEY}`);
  } finally { server.close(); }
});

test("approve, answer, stop and undo call their routes", async () => {
  const { server, seen, url } = await fakeXyro((req, res) => {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(req.url.startsWith("/v1/xyro/undo") ? '{"restored":["a"]}' : '{"ok":true}');
  });
  try {
    const c = new XyroClient(url, KEY);
    await c.approve("a1", true);
    await c.answer("q1", ["Red"], "x");
    await c.stop("api-s");
    assert.deepEqual(await c.undo("api-s", 2), ["a"]);
    assert.deepEqual(seen.map((s) => s.url), ["/v1/xyro/approval/a1", "/v1/xyro/answer/q1", "/v1/xyro/stop/api-s", "/v1/xyro/undo/api-s/2"]);
    assert.deepEqual(seen[0].body, { approved: true });
    assert.deepEqual(seen[1].body, { answers: ["Red"], other: "x" });
  } finally { server.close(); }
});

test("original fetches a file's copy from before a reply", async () => {
  const { server, seen, url } = await fakeXyro((req, res) => {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ path: "C:\\p\\a b.lua", existed: true, text: "old" }));
  });
  try {
    const o = await new XyroClient(url, KEY).original("api-s", 3, "C:\\p\\a b.lua");
    assert.deepEqual(o, { existed: true, text: "old" });
    assert.equal(seen[0].method, "GET");
    assert.equal(seen[0].url, "/v1/xyro/original/api-s/3?path=C%3A%5Cp%5Ca%20b.lua");
  } finally { server.close(); }
});

test("ids in routes are escaped", async () => {
  const { server, seen, url } = await fakeXyro((req, res) => { res.writeHead(200); res.end("{}"); });
  try {
    await new XyroClient(url, KEY).stop("a/b?c");
    assert.equal(seen[0].url, "/v1/xyro/stop/a%2Fb%3Fc");
  } finally { server.close(); }
});

test("a wrong key gives a plain-English message without the key in it", async () => {
  const { server, url } = await fakeXyro(() => {});
  try {
    await assert.rejects(new XyroClient(url, "xyro_wrong").models(), (e) => {
      assert.match(e.message, /API key/);
      assert.match(e.message, /Set API key/);
      assert.ok(!e.message.includes("xyro_wrong"));
      return true;
    });
  } finally { server.close(); }
});

test("the server's own error message is passed on", async () => {
  const { server, url } = await fakeXyro((req, res) => {
    res.writeHead(409, { "content-type": "application/json" });
    res.end(JSON.stringify({ error: { message: "Wait for this chat to finish, or stop it, before undoing." } }));
  });
  try {
    await assert.rejects(new XyroClient(url, KEY).undo("api-s", 1), /Wait for this chat to finish/);
  } finally { server.close(); }
});

test("Xyro not running gives a plain-English message", async () => {
  const { server, url } = await fakeXyro(() => {});
  server.close();
  await new Promise((r) => setTimeout(r, 50));
  await assert.rejects(new XyroClient(url, KEY).models(), /Can't reach Xyro/);
});

test("a stream can be cancelled", async () => {
  const { server, url } = await fakeXyro((req, res) => {
    res.writeHead(200, { "content-type": "text/event-stream" });
    res.write('data: {"type":"session","id":"api-x"}\n\n');           // then never ends
  });
  try {
    const ac = new AbortController();
    const evs = [];
    const p = new XyroClient(url, KEY).chat({ message: "x" }, (e) => { evs.push(e); ac.abort(); }, ac.signal);
    await p;                                                            // resolves quietly when cancelled
    assert.equal(evs[0].type, "session");
  } finally { server.closeAllConnections?.(); server.close(); }
});

test("the key is never sent to another computer", async () => {
  const { isLocalUrl } = await import("../out/client.js");
  for (const ok of ["http://127.0.0.1:8800", "http://localhost:8800/", "http://[::1]:8800"]) assert.equal(isLocalUrl(ok), true, ok);
  for (const bad of ["http://evil.example", "https://127.0.0.1.evil.example", "http://192.168.1.5:8800", "file:///c:/x", "not a url"])
    assert.equal(isLocalUrl(bad), false, bad);
  const c = new XyroClient("http://evil.example", KEY);
  await assert.rejects(() => c.models(), (e) => /this PC/.test(e.message) && !e.message.includes(KEY));
});
