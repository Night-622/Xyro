# Faster models and live progress — design

## Why
Ultra was unusable: it loaded from the D: hard drive (182 MB/s), took 38 min to load and over
an hour to read one message. While a model loads or reads, the site shows nothing, so the user
can't tell if it's working. The user wants Ultra faster, frequent updates from every model, and
each model set up the fastest way this PC allows.

## Goals
- Ultra runs from the E: NVMe (measured 5.4 GB/s), so it's about 30x faster than from D:.
- Every model reports progress while it loads, reads the prompt and writes.
- A model reads its long fixed instructions once, ever, not once per new chat.
- Each model uses the placement and batch settings that measured fastest on this PC.

## Non-goals
- The colibri-style expert cache (design phase 3). Not needed once Ultra is on NVMe.
- The ask-the-user tool and UI navigation: next, as their own piece of work.

## Anti-goals
- A progress display that guesses or invents numbers. Every figure comes from llama-server.
- Slowing down Mini, Xyro or Max to speed up Ultra.

## Approaches considered (for Ultra)
1. **Move Ultra to NVMe (chosen).** The user wiped E: (512 GB NVMe) for it.
2. Hot experts on NVMe, the rest on the HDD: weeks of engine work for 2–3x.
3. A smaller 1-bit Ultra: 1.6x faster, noticeably less smart.

## Design
1. **Ultra on E:** copy the shards to `E:\XyroModels\xyro-ultra` and point the config there.
   The D: copy stays as a backup until Ultra is tested on E:.
2. **Live progress** (all models), shown in the status bar and on the reply that is waiting:
   - Loading: llama-server's `/models/sse` streams load progress (0–100 %) per stage.
   - Reading the prompt: `return_progress: true` streams processed/total tokens. Shown as
     "Reading your message 42 % (1,430 / 3,400 tokens)" with time left.
   - Writing: words per second, updated live.
   - A heartbeat every few seconds with elapsed time, so the page never looks frozen.
3. **Saved instructions:** start llama-server with `--slot-save-path` and one slot (`-np 1`).
   After a model reads its fixed instructions (rules and tools), save them to disk. On the next
   load, restore them before the first chat. The parts that change (date, memory) move out of the
   fixed instructions to the end of the conversation, so they don't spoil the saved part.
4. **Fastest settings per model:** measure each model with llama-bench and short real chats
   across placements (`--fit` versus experts in RAM), batch sizes (512, 2048, 4096) and threads.
   Record the results in `docs/benchmarks.md` and set the winners in `config/xyro.toml`.
5. **Model switches don't break chats silently:** when a chat is running on another model, the
   site says which model is busy instead of ending it with "ReadError".

## Left to the builder
How the progress looks on the page, the heartbeat interval, and the cache file naming.
