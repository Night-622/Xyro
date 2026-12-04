# Recall: an "HDD" for Xyro's memory — design (short)

## Why
The owner wants more memory without losing speed: the context is the AI's RAM (fast, but every word
is re-read each step); a searchable archive on disk is its HDD. Only what's relevant comes back.

## Decided by the owner
- On E: or C:. While a chat is in use its archive is ready to use; once it isn't needed, it is compacted
  into the best file format for that.

## How (builder's calls)
- Lives in `E:\XyroRecall` (fast NVMe, room to spare; C: is kept free), or `Xyro Files\.xyro\recall` if E:
  is missing. Setting `recall_dir` in `config/xyro.toml`.
- `xyro/recall.py`: `Recall(root)`:
  - **Text** per chat in `chats/<id>.jsonl` while in use, **zstd-compressed** (`.jsonl.zst`, Python 3.14's
    `compression.zstd`: zip-like size, much faster to unpack) after 5 idle minutes; unpacked again
    automatically when needed.
  - **Search index**: SQLite FTS5, contentless (it stores where words occur, not the text), so it stays
    small and is always searchable.
  - `add(chat, title, role, text)` (split into ~1,200-character pieces), `search(query, k, exclude)`,
    `compress_idle(seconds, active)`, `forget(chat)`.
- **What goes in**: every finished turn of every chat (the owner's messages, Xyro's replies, tool
  results up to 6,000 characters each), archived when the run ends, so a later summary loses nothing.
- **Automatic recall**: when a message starts a run, the archive is searched with it; up to 3 relevant
  pieces from *other* chats (or from this chat's summarised past) are added as a short note to that
  message. Only pieces sharing at least two meaningful words with it count. The note stays the same for
  the whole run (saved instructions keep working).
- **`recall(query)` tool**: Xyro searches the archive itself when it knows it needs something.
- Deleting a chat removes it from the archive.

## Anti-goals
- Slowing replies: search is milliseconds; at most ~1,000 tokens are added.
- Private data (keys) in the archive: only chat text goes in.
