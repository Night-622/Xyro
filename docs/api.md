# Using Xyro from other apps

Xyro serves an API on the same address as the site, **`http://127.0.0.1:8800/v1`**, for programs on
this PC. Create a key on the site (**🔑 API keys** in the sidebar). It's shown once, so copy it then.
Send it as `Authorization: Bearer xyro_…` (or `x-api-key: xyro_…`).

Model names: `xyro-nano`, `xyro`, `xyro-pro`, `xyro-max`, `xyro-ultra` (the old `xyro-mini` still works and means `xyro`) (`GET /v1/models` lists the ones available).
Only one model fits in memory: if another chat is using a different model (or the same chat is still
answering), the OpenAI endpoint answers `409 model_busy` and the native stream sends a `busy` event.

## What a key may do

Each key has a policy, which you can change on the site at any time:

| Policy | When Xyro needs approval (writing outside Xyro Files, running a command, an MCP call…) |
|---|---|
| **Refuse** (default) | It's refused and Xyro is told why. Reading, searching and writing inside Xyro Files still work. |
| **Ask me** | It waits in the site's **Waiting for you** panel. No answer within 10 minutes means no. |
| **Trusted** | Writes, commands, MCP calls and skills run without asking. Deletes, plans and changes to Xyro itself still wait for you. |

Revoking a key stops it at once, including chats that are still running.

## 1. OpenAI-compatible (easiest)

Anything that speaks the OpenAI chat API works: point it at the base URL and use your key.

- **Without `tools`**, the **full Xyro** answers: it can read and write files, search the web, use
  skills and memory, then replies. Its tool use shows up as `reasoning_content` when streaming.
- **With `tools`**, the request goes **straight to the model**, so apps with their own tool loop
  (Continue, Cline and similar VS Code extensions) work normally.

```python
from openai import OpenAI   # pip install openai

client = OpenAI(base_url="http://127.0.0.1:8800/v1", api_key="xyro_...")
r = client.chat.completions.create(
    model="xyro",
    messages=[{"role": "user", "content": "Make a Luau script that spawns a part every 2 seconds."}],
)
print(r.choices[0].message.content)
```

```bash
curl http://127.0.0.1:8800/v1/chat/completions \
  -H "Authorization: Bearer xyro_..." -H "Content-Type: application/json" \
  -d '{"model": "xyro", "messages": [{"role": "user", "content": "Hi!"}]}'
```

**VS Code (Continue, Cline and similar):** choose an "OpenAI-compatible" provider, base URL
`http://127.0.0.1:8800/v1`, your key, model `xyro`.

## 2. Native Xyro stream (progress, questions, sessions)

`POST /v1/xyro/chat` streams the same events the site gets, as `data: {json}` lines: `session`,
`loading`, `reading`, `speed`, `text`, `thinking`, `tool_start`, `tool_end`, `question`, `approval`,
`approval_auto`, `heartbeat`, `checkpoint`, `done`.

Body: `{"message": "...", "model": "xyro", "session_id": "my-chat", "effort": "medium",
"plan_mode": false, "project": "C:/Games/My Obby"}`. Everything except `message` is optional. Reusing a
`session_id` continues that chat; chats belong to the key that started them. A `project` folder sets where
relative paths go; writing there still follows the key's policy (only folders you choose on the site
with `/project` let Xyro write without asking). Each response's `session` event (and, for the
OpenAI endpoint, the `x-xyro-session` header) gives the chat id, so you can stop it.

```python
import json, httpx

H = {"Authorization": "Bearer xyro_..."}
with httpx.stream("POST", "http://127.0.0.1:8800/v1/xyro/chat", headers=H, timeout=None,
                  json={"message": "List the .lua files in my project", "session_id": "demo"}) as r:
    for line in r.iter_lines():
        if line.startswith("data: "):
            ev = json.loads(line[6:])
            if ev["type"] == "text":
                print(ev["text"], end="", flush=True)
```

Answering: `POST /v1/xyro/answer/{id}` with `{"answers": ["Red"], "other": ""}` for a `question`;
`POST /v1/xyro/approval/{id}` with `{"approved": true}` for an `approval` (only writes, commands, MCP
calls and skills; deletes, plans and self-edits can only be approved on the site);
`POST /v1/xyro/stop/{session_id}` stops a chat; `POST /v1/xyro/undo/{session_id}/{turn}` puts back the
files one reply changed (the turn from its `checkpoint` event; the chat must have finished).
`GET /v1/xyro/original/{session_id}/{turn}?path=…` gives a text file as it was before that reply changed it
(`{"path", "existed", "text"}`; only files that reply saved a copy of). The `session` event carries the reply's
`turn`.

`GET /v1/models` also gives each model's current name (`display`, its chosen one when Personality is on),
its site command (`command`) and its first words (`greeting`, empty when it has none).

## 3. From a Roblox Studio plugin (Luau)

Studio plugins may call `localhost`. `HttpService` can't read streams, so use the OpenAI endpoint
without `stream`:

```lua
local HttpService = game:GetService("HttpService")

local function askXyro(prompt)
	local response = HttpService:RequestAsync({
		Url = "http://127.0.0.1:8800/v1/chat/completions",
		Method = "POST",
		Headers = {
			["Content-Type"] = "application/json",
			["Authorization"] = "Bearer xyro_...",
		},
		Body = HttpService:JSONEncode({
			model = "xyro",
			messages = { { role = "user", content = prompt } },
		}),
	})
	if not response.Success then
		error("Xyro: " .. response.StatusCode .. " " .. response.Body)
	end
	return HttpService:JSONDecode(response.Body).choices[1].message.content
end

print(askXyro("Write a Luau function that makes a part glow."))
```

Keep keys out of games you publish: this API is only for this PC (`127.0.0.1`).
