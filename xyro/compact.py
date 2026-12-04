"""Shrinking long chats: older turns become one summary note, recent turns stay word for word."""
from __future__ import annotations

import json

import httpx

SUMMARY_TAG = "[Summary of the earlier conversation]"


def _chars(m: dict) -> int:
    c = m.get("content")
    n = len(c) if isinstance(c, str) else sum(len(p.get("text", "")) + (1500 if p.get("type") == "image_url" else 0)
                                              for p in (c or []))
    return n + sum(len(t["function"].get("arguments", "")) for t in m.get("tool_calls") or [])


def _is_summary(m: dict) -> bool:
    return m.get("role") == "user" and isinstance(m.get("content"), str) and m["content"].startswith(SUMMARY_TAG)


def split_for_compaction(messages: list[dict], keep_chars: int) -> tuple[list[dict], list[dict]]:
    """Split into (old, recent) so recent fits in about `keep_chars` characters.

    The cut is never just before a tool result (it must stay with the call that made it), so it can
    fall inside one long turn. If the old part would only be an earlier summary, nothing is split.
    """
    cuts = [i for i in range(1, len(messages)) if messages[i].get("role") != "tool"]
    if not cuts:
        return [], list(messages)
    tail, sizes = 0, {}
    for i in range(len(messages) - 1, 0, -1):
        tail += _chars(messages[i])
        sizes[i] = tail
    fitting = [i for i in cuts if sizes[i] <= keep_chars]
    cut = fitting[0] if fitting else cuts[-1]
    old = messages[:cut]
    if not fitting and sizes.get(1, 0) <= keep_chars:
        return [], list(messages)
    if all(_is_summary(m) for m in old) or sum(_chars(m) for m in messages) <= keep_chars:
        return [], list(messages)
    return list(old), list(messages[cut:])


def _transcript(messages: list[dict], limit_chars: int) -> str:
    lines = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(p.get("text", "[image]") for p in content)
        content = (content or "").strip()
        if m.get("role") == "tool":
            content = content[:2000] + (" ...(cut)" if len(content) > 2000 else "")
        for c in m.get("tool_calls") or []:
            content += f"\n(called {c['function']['name']} {c['function']['arguments'][:300]})"
        lines.append(f"{m.get('role', '?').upper()}: {content}")
    text = "\n\n".join(lines)
    return text[-limit_chars:]  # keep the most recent part if it is still too long


async def summarise(base_url: str, old: list[dict], limit_chars: int) -> str:
    prompt = ("Summarise this conversation so far for yourself, so you can carry on without it. Keep: the user's "
              "goals and preferences, decisions made, files and folders created or changed (with paths), commands "
              "run and their results, and anything still to do. Use short bullet points. No preamble.\n\n"
              + _transcript(old, limit_chars))
    body = {"messages": [{"role": "user", "content": prompt}], "reasoning_effort": "none",
            "max_tokens": 1200, "temperature": 0.3}
    async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
        r = await client.post(f"{base_url}/v1/chat/completions", json=body)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


async def compact(base_url: str, session: dict, ctx_tokens: int) -> str | None:
    """Replace older turns with a summary. Returns the summary, or None if there was nothing to shrink."""
    # Keep about a quarter of the context (~3.5 characters per token) word for word.
    old, recent = split_for_compaction(session["messages"], keep_chars=int(ctx_tokens * 3.5 * 0.25))
    if not old:
        return None
    summary = await summarise(base_url, old, limit_chars=ctx_tokens * 2)
    todos = session.get("todos")
    note = f"{SUMMARY_TAG}\n{summary}"
    if todos:
        note += "\n\nCurrent to-do list: " + json.dumps(todos, ensure_ascii=False)
    session["messages"] = [{"role": "user", "content": note}] + recent
    session["ctx_used"] = 0
    session.pop("ctx_msgs", None)
    if "recall_n" in session:            # keep the archive pointer on the same messages
        n = session["recall_n"]
        session["recall_n"] = 1 + (n - len(old)) if n > len(old) else 1
    return summary
