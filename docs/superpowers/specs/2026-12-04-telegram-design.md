# Xyro on the owner's phone (Telegram) — design (short)

## Why
The owner wants Xyro to message his phone, and chose Telegram so he can also reply: approve things,
answer questions and give Xyro tasks while away from the PC.

## Decided by the owner
Telegram (free, two-way) over ntfy (one-way).

## How (builder's calls)
- `xyro/telegram.py`: a bridge inside the site (asyncio task) using Telegram's long polling
  (`getUpdates`), so no public address or tunnel is needed. Bot API calls go through one injectable
  function (tests use a fake).
- **Pairing:** the owner pastes the bot token in ⚙ Settings → Phone. The site shows a pairing code; he sends
  `/start <code>` to the bot; that chat id is stored and from then on the bot answers **only that chat**
  (everyone else is ignored). Token and chat id live in `.xyro/telegram.json` (private data; never logged,
  never sent to the page after saving).
- **Messages to the phone:** an approval or question waiting (inline buttons answer it through the same
  futures the site uses); a reply that took more than 60 s finishing (its start, up to ~1,000 characters);
  `POST /v1/xyro/notify` for apps with a key (the GitHub agent posts its result there); a `notify(message)`
  tool for the model ("text me when it's done").
- **Messages from the phone:** text starts or continues a chat (`tg-<chat id>`) on the default model;
  `/new`, `/model <name or command>`, `/stop`. Replies come back as plain text (split under Telegram's
  4,096-character limit).
- Settings: one switch "Phone messages" (on once paired), plus Unpair.

## Anti-goals
- Anyone but the paired chat getting answers or seeing anything.
- The token in logs, chats, the page or the repository.
- Approving deletes or changes to Xyro itself from the phone (same rule as API keys: those stay on the site).

## Approaches considered
- **Long polling (chosen):** works behind home internet with nothing exposed.
- Webhook: needs a public HTTPS address (a tunnel); more moving parts and an exposed endpoint.
