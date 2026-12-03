"""Shrinking long chats: older turns become one summary note, recent turns stay word for word."""
from __future__ import annotations

import json

import httpx

SUMMARY_TAG = "[Summary of the earlier conversation]"


def split_for_compaction(messages: list[dict], keep_user_turns: int = 2) -> tuple[list[dict], list[dict]]:
    """Split into (old, recent). Recent starts at a user message, so tool calls stay with their results."""
    starts = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    if len(starts) <= keep_user_turns:
        return [], list(messages)
    cut = starts[-keep_user_turns]
    return list(messages[:cut]), list(messages[cut:])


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


async def compact(base_url: str, session: dict, ctx_tokens: int, keep_user_turns: int = 2) -> str | None:
    """Replace older turns with a summary. Returns the summary, or None if there was nothing to shrink."""
    old, recent = split_for_compaction(session["messages"], keep_user_turns)
    if not old:
        return None
    summary = await summarise(base_url, old, limit_chars=ctx_tokens * 2)
    todos = session.get("todos")
    note = f"{SUMMARY_TAG}\n{summary}"
    if todos:
        note += "\n\nCurrent to-do list: " + json.dumps(todos, ensure_ascii=False)
    session["messages"] = [{"role": "user", "content": note}] + recent
    session["ctx_used"] = 0
    return summary
