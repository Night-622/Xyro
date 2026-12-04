"""Xyro as a GitHub agent: a comment like "@xyro <code> fix the jump bug" on an issue or pull request
starts the full Xyro on the owner's PC (a self-hosted GitHub Actions runner), working in a checkout of
the repository. Its changes go to a new branch and pull request (or onto the pull request it was asked
on), and it replies in the thread.

Run by .github/workflows/xyro-agent.yml. Settings come from the runner's .env file on the PC, never from
the repository: XYRO_API_KEY (a "trusted" key made on the site), XYRO_CODE (the code a comment must
contain), XYRO_SITE (default http://127.0.0.1:8800). Only comments by the repository's owner count.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

MAX_COMMENT = 60000          # GitHub allows 65,536 characters per comment
MENTION = re.compile(r"@xyro\b", re.I)


# --- pure parts (tested) ---------------------------------------------------------------------------
def parse_request(body: str, code: str, commands: dict[str, str]) -> dict | None:
    """The task in a comment, or None unless it mentions @xyro and contains the code as a whole word."""
    if not code or not body or not MENTION.search(body):
        return None
    if not re.search(rf"(?<![\w]){re.escape(code)}(?![\w])", body):
        return None
    text = MENTION.sub("", body)
    text = re.sub(rf"(?<![\w]){re.escape(code)}(?![\w])", "", text, count=1)
    text = re.sub(r"[ \t]+", " ", text).strip()
    model = None
    m = re.match(r"(/[\w-]+)\s*(.*)", text, re.S)
    if m and m.group(1).lower() in commands:
        model, text = commands[m.group(1).lower()], m.group(2).strip()
    if not text:
        return None
    return {"task": text, "model": model}


def request_from_event(event: dict, repo: str) -> tuple[str, str, str]:
    """(text, author association, where to react) for a new comment, or for a new issue's description."""
    comment, issue = event.get("comment"), event.get("issue") or {}
    if comment:
        return (comment.get("body") or "", comment.get("author_association", ""),
                f"/repos/{repo}/issues/comments/{comment['id']}/reactions")
    return (issue.get("body") or "", issue.get("author_association", ""),
            f"/repos/{repo}/issues/{issue.get('number', 0)}/reactions")


def allowed(author_association: str) -> bool:
    """Only the repository's owner can start Xyro on their PC."""
    return author_association == "OWNER"


def session_id(repo: str, number: int) -> str:
    """One Xyro chat per issue or pull request, so follow-up comments continue it."""
    return "gh-" + re.sub(r"[^A-Za-z0-9_-]", "-", repo) + f"-{number}"


def branch_name(number: int, stamp: str) -> str:
    return f"xyro/issue-{number}-{stamp}"


def reply_comment(model: str, text: str, pr_url: str | None, error: str | None) -> str:
    if error:
        body = f"**{model}** couldn't finish: {error}"
    else:
        text = re.sub(r"\n{3,}", "\n\n", text)       # tool steps leave runs of blank lines
        body = f"**{model}:**\n\n{text.strip() or '(no reply)'}"
        body += (f"\n\n**Changes:** {pr_url}" if pr_url else "\n\n_(Xyro didn't change any files.)_")
    if len(body) > MAX_COMMENT:
        body = body[:MAX_COMMENT] + "\n\n…(cut: the full reply is in the Xyro chat on the PC)"
    return body


# --- talking to GitHub and Xyro ---------------------------------------------------------------------
def _gh(method: str, path: str, token: str, data: dict | None = None) -> dict:
    import httpx
    r = httpx.request(method, f"https://api.github.com{path}", json=data, timeout=60, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"})
    r.raise_for_status()
    return r.json() if r.content else {}


def _git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def _commands(site: str, key: str) -> dict[str, tuple[str, str]]:
    """Slash command -> (model id, display name), the old ones and each model's own."""
    import httpx
    models = httpx.get(f"{site}/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=30).json()["data"]
    out: dict[str, tuple[str, str]] = {}
    old = {"xyro-nano": "/nano", "xyro": "/xyro", "xyro-pro": "/pro", "xyro-max": "/max", "xyro-ultra": "/ultra"}
    for m in models:
        disp = m.get("display") or m["id"]
        for c in (m.get("command"), old.get(m["id"])):
            if c:
                out[c.lower()] = (m["id"], disp)
    return out


def _run_xyro(site: str, key: str, message: str, model: str, sid: str, project: str, progress) -> str:
    """Stream one Xyro turn; returns its reply text. `progress(line)` gets short status lines."""
    import httpx
    text, last = "", 0.0
    body = {"message": message, "model": model, "session_id": sid, "project": project, "questions": False}
    with httpx.stream("POST", f"{site}/v1/xyro/chat", json=body, timeout=httpx.Timeout(None, connect=30),
                      headers={"Authorization": f"Bearer {key}"}) as r:
        if r.status_code != 200:
            raise RuntimeError(f"Xyro said {r.status_code}: {r.read().decode('utf-8', 'replace')[:300]}")
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            t = ev.get("type")
            if t == "text":
                text += ev.get("text", "")
            elif t == "turn_end":
                text += "\n\n"
            elif t == "busy":
                raise RuntimeError(f"another chat is using {ev.get('model', 'the model')}; try again when it's done")
            elif t == "error":
                raise RuntimeError(ev.get("text", "unknown error"))
            elif t == "tool_start" and time.monotonic() - last > 20:
                last = time.monotonic()
                progress(f"working: {ev.get('name')}…")
    return text.strip()


def main() -> int:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    token, repo = os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"]
    site = os.environ.get("XYRO_SITE", "http://127.0.0.1:8800").rstrip("/")
    key, code = os.environ.get("XYRO_API_KEY", ""), os.environ.get("XYRO_CODE", "")
    work = os.environ["GITHUB_WORKSPACE"]
    issue = event.get("issue") or {}
    number = int(issue.get("number", 0))
    text, author, react = request_from_event(event, repo)
    if not allowed(author):
        print("Not from the repository's owner: ignored.")
        return 0
    if not key:
        print("XYRO_API_KEY isn't set in the runner's .env file.")
        return 1
    try:
        commands = _commands(site, key)
    except Exception as e:
        _gh("POST", f"/repos/{repo}/issues/{number}/comments", token,
            {"body": f"Xyro isn't reachable on the PC ({type(e).__name__}). Is it running?"})
        return 1
    req = parse_request(text, code, {c: v[0] for c, v in commands.items()})
    if req is None:
        print("No @xyro request with the right code: ignored.")
        return 0
    model = req["model"] or "xyro"
    display = next((d for (mid, d) in commands.values() if mid == model), model)

    _gh("POST", react, token, {"content": "eyes"})
    status = _gh("POST", f"/repos/{repo}/issues/{number}/comments", token,
                 {"body": f"**{display}** is on it…"})

    def progress(line: str) -> None:
        try:
            _gh("PATCH", f"/repos/{repo}/issues/comments/{status['id']}", token, {"body": f"**{display}** {line}"})
        except Exception:
            pass

    is_pr = "pull_request" in issue
    base = _git("rev-parse", "--abbrev-ref", "HEAD", cwd=work).strip()
    if is_pr:                                     # work on the pull request's own branch (same repo only)
        pr = _gh("GET", f"/repos/{repo}/pulls/{number}", token)
        if pr["head"]["repo"]["full_name"] != repo:
            progress("can't work on a pull request from another repository.")
            return 0
        base = pr["head"]["ref"]
        _git("fetch", "origin", base, cwd=work)
        _git("checkout", "-B", base, f"origin/{base}", cwd=work)
    # asked in a comment: the issue's description is context; asked in the description: it's the request
    context = (issue.get("body") or "").strip()[:6000] if event.get("comment") else ""
    message = (f"GitHub {'pull request' if is_pr else 'issue'} #{number} in {repo}: {issue.get('title', '')}\n\n"
               f"{context}\n\n"
               f"The owner asks: {req['task']}\n\n"
               "You're working in a fresh checkout of this repository (your current folder). Make the change "
               "here, keep it focused, run the tests if the project has them, then say briefly what you did. "
               "Don't commit or push: that happens automatically after you finish.")
    pr_url, error, reply = None, None, ""
    try:
        reply = _run_xyro(site, key, message, model, session_id(repo, number), work, progress)
        if _git("status", "--porcelain", cwd=work).strip():
            ident = ["-c", "user.name=Xyro", "-c", "user.email=xyro@users.noreply.github.com"]
            first = req["task"].splitlines()[0][:60]
            if is_pr:
                _git("add", "-A", cwd=work)
                _git(*ident, "commit", "-m", f"Xyro: {first}", cwd=work)
                _git("push", "origin", f"HEAD:{base}", cwd=work)
                pr_url = issue.get("html_url")
            else:
                branch = branch_name(number, time.strftime("%Y%m%d-%H%M%S"))
                _git("checkout", "-b", branch, cwd=work)
                _git("add", "-A", cwd=work)
                _git(*ident, "commit", "-m", f"Xyro: {first}", cwd=work)
                _git("push", "origin", branch, cwd=work)
                pr = _gh("POST", f"/repos/{repo}/pulls", token, {
                    "title": f"Xyro: {first}", "head": branch, "base": base,
                    "body": f"Asked in #{number}: {req['task'][:2000]}\n\n{reply[:20000]}"})
                pr_url = pr["html_url"]
    except Exception as e:
        error = f"{type(e).__name__}: {e}"[:500]
    _gh("PATCH", f"/repos/{repo}/issues/comments/{status['id']}", token,
        {"body": reply_comment(display, reply, pr_url, error)})
    try:                                          # and a message on the owner's phone, if it's set up
        import httpx
        note = (f"{display} couldn't finish #{number}: {error}" if error else
                f"{display} finished #{number} ({issue.get('title', '')}): {pr_url or 'no file changes'}")
        httpx.post(f"{site}/v1/xyro/notify", json={"text": note}, timeout=15,
                   headers={"Authorization": f"Bearer {key}"})
    except Exception:
        pass
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
