"""Commands, web access, to-do lists, skills, memory and planning mode."""
from __future__ import annotations

import asyncio
import html
import re
import subprocess
import threading
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from ..config import ROOT
from .base import Tool, ToolContext, ToolResult, i, params, s

SKILLS_DIR = ROOT / "skills"
# Claude Code's personal skills (same SKILL.md format), read-only. Xyro's own skills win on name clashes.
CLAUDE_SKILLS_DIR = Path.home() / ".claude" / "skills"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Xyro/0.1"}


# --- commands ----------------------------------------------------------------
class Job:
    """A command running in the background; a thread collects its output."""

    def __init__(self, command: str, workdir: Path):
        self.command, self.output, self.read_upto = command, [], 0
        self.proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=str(workdir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.output.append(line)
            if len(self.output) > 20_000:     # keep memory bounded on chatty commands
                del self.output[:10_000]
                self.read_upto = max(0, self.read_upto - 10_000)

    def take_new(self) -> str:
        new = self.output[self.read_upto:]
        self.read_upto = len(self.output)
        return "".join(new)


JOBS: dict[str, Job] = {}


async def command_output(ctx: ToolContext, job_id: str) -> ToolResult:
    job = JOBS.get(job_id)
    if job is None:
        return ToolResult(f"No background job {job_id!r}. Jobs: {', '.join(JOBS) or 'none'}", is_error=True)
    code = job.proc.poll()
    if code is not None:
        job.thread.join(timeout=2)             # collect the last lines
    out = job.take_new()
    if len(out) > 30_000:
        out = "...(cut)...\n" + out[-30_000:]
    state = "running" if code is None else f"finished (exit {code})"
    return ToolResult(f"[{job_id}: {state}]\n{out}".strip())


async def stop_command(ctx: ToolContext, job_id: str) -> ToolResult:
    job = JOBS.get(job_id)
    if job is None:
        return ToolResult(f"No background job {job_id!r}.", is_error=True)
    if job.proc.poll() is None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(job.proc.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return ToolResult(f"Stopped job {job_id}.")


async def run_command(ctx: ToolContext, command: str, cwd: str = "", timeout_seconds: int = 120,
                      background: bool = False) -> ToolResult:
    workdir = ctx.resolve(cwd) if cwd else ctx.workspace
    how = "in the background" if background else ""
    if not await ctx.approve(f"Run a command {how}".strip(), f"{command}\n\n(in {workdir})", "command"):
        return ToolResult("The user declined to run this command.", is_error=True)
    if background:
        job_id = uuid.uuid4().hex[:6]
        JOBS[job_id] = Job(command, workdir)
        return ToolResult(f"Started job {job_id}. Check it with command_output, stop it with stop_command.")

    def _run() -> subprocess.CompletedProcess:
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=str(workdir), capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=max(5, min(timeout_seconds, 3600)), creationflags=subprocess.CREATE_NO_WINDOW)

    try:
        r = await asyncio.to_thread(_run)
    except subprocess.TimeoutExpired:
        return ToolResult(f"Timed out after {timeout_seconds}s.", is_error=True)
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
    if len(out) > 30_000:
        out = out[:15_000] + "\n...(cut)...\n" + out[-15_000:]
    return ToolResult(f"exit code {r.returncode}\n{out}".strip(), is_error=r.returncode != 0)


# --- web ---------------------------------------------------------------------
def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    return re.sub(r"\n\s*\n+", "\n\n", raw).strip()


async def web_fetch(ctx: ToolContext, url: str, max_chars: int = 20000) -> ToolResult:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers=UA) as c:
            r = await c.get(url)
    except httpx.HTTPError as e:
        return ToolResult(f"Could not fetch {url}: {e}", is_error=True)
    ctype = r.headers.get("content-type", "")
    text = _html_to_text(r.text) if "html" in ctype else r.text
    return ToolResult(f"[{r.status_code}] {url}\n\n{text[:max_chars]}")


async def web_search(ctx: ToolContext, query: str, max_results: int = 8) -> ToolResult:
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers=UA) as c:
            r = await c.post("https://html.duckduckgo.com/html/", data={"q": query})
    except httpx.HTTPError as e:
        return ToolResult(f"Search failed: {e}", is_error=True)
    results = []
    for m in re.finditer(r'(?s)class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>', r.text):
        href, title, snip = m.groups()
        q = parse_qs(urlparse(html.unescape(href)).query)
        link = unquote(q["uddg"][0]) if "uddg" in q else html.unescape(href)
        results.append(f"- {_html_to_text(title)}\n  {link}\n  {_html_to_text(snip)}")
        if len(results) >= max_results:
            break
    return ToolResult("\n".join(results) if results else "No results.")


# --- to-dos ------------------------------------------------------------------
async def todo_write(ctx: ToolContext, todos: list[dict]) -> ToolResult:
    clean = [{"content": str(t.get("content", "")), "status": t.get("status", "pending")} for t in todos]
    ctx.session["todos"] = clean
    await ctx.emit({"type": "todos", "todos": clean})
    mark = {"completed": "[x]", "in_progress": "[~]"}
    return ToolResult("\n".join(f"{mark.get(t['status'], '[ ]')} {t['content']}" for t in clean))


# --- skills ------------------------------------------------------------------
def parse_skill(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"(?s)^---\s*\n(.*?)\n---\s*\n?(.*)$", text)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    if "name" not in meta or "description" not in meta:
        return None
    return {"name": meta["name"], "description": meta["description"], "body": m.group(2), "path": str(path)}


def list_skills() -> list[dict]:
    out, seen = [], set()
    for folder in (SKILLS_DIR, CLAUDE_SKILLS_DIR):
        for f in sorted(folder.glob("*/SKILL.md")):
            try:
                sk = parse_skill(f)
            except (OSError, UnicodeDecodeError):
                continue
            if sk and sk["name"] not in seen:
                seen.add(sk["name"])
                out.append(sk)
    return out


async def load_skill(ctx: ToolContext, name: str) -> ToolResult:
    for sk in list_skills():
        if sk["name"] == name:
            folder = Path(sk["path"]).parent
            extras = [str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file() and p.name != "SKILL.md"]
            more = f"\n\nOther files in this skill (read with read_file, folder {folder}): {extras}" if extras else ""
            return ToolResult(f"# Skill: {name}\n\n{sk['body']}{more}")
    return ToolResult(f"No skill named {name!r}. Available: {[s['name'] for s in list_skills()]}", is_error=True)


async def save_skill(ctx: ToolContext, name: str, description: str, body: str) -> ToolResult:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,48}", name):
        return ToolResult("Skill names are lowercase letters, digits and dashes.", is_error=True)
    path = SKILLS_DIR / name / "SKILL.md"
    content = f"---\nname: {name}\ndescription: {description}\n---\n\n{body.strip()}\n"
    verb = "Update" if path.exists() else "Add"
    if not await ctx.approve(f"{verb} skill '{name}'", content, "skill"):   # skills change Xyro itself
        return ToolResult("The user declined this skill.", is_error=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return ToolResult(f"Saved skill {name} at {path}. It is available from the next message.", files=[str(path)])


# --- memory ------------------------------------------------------------------
def memory_file(ctx: ToolContext) -> Path:
    return ctx.workspace / ".xyro" / "memory.md"


async def remember(ctx: ToolContext, fact: str) -> ToolResult:
    f = memory_file(ctx)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(f"- ({date.today().isoformat()}) {fact.strip()}\n")
    return ToolResult("Saved to long-term memory.")


async def forget(ctx: ToolContext, text: str) -> ToolResult:
    f = memory_file(ctx)
    if not f.exists():
        return ToolResult("Memory is empty.")
    lines = f.read_text(encoding="utf-8").splitlines()
    keep = [l for l in lines if text.lower() not in l.lower()]
    f.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    return ToolResult(f"Removed {len(lines) - len(keep)} memory line(s).")


# --- planning mode -----------------------------------------------------------
async def submit_plan(ctx: ToolContext, plan: str) -> ToolResult:
    """Ends planning mode, but only if the user approves the plan."""
    if not ctx.session.get("plan_mode"):
        return ToolResult("Not in planning mode; just carry on.")
    ok = await ctx.approve("Approve this plan?", plan, "plan")
    if ok:
        ctx.session["plan_mode"] = False
        await ctx.emit({"type": "mode", "plan_mode": False})
        return ToolResult("The user approved the plan. Planning mode is off: carry it out now, step by step.")
    return ToolResult("The user did not approve the plan. Ask what to change, then revise it.", is_error=True)


# --- questions -----------------------------------------------------------------
async def ask_user(ctx: ToolContext, question: str, options: list[dict], multi_select: bool = False) -> ToolResult:
    """Pause and ask the user a question with 2-4 clickable options (they can also type an answer)."""
    if ctx.ask is None:
        return ToolResult("No one is available to answer questions here; decide yourself and say what you assumed.",
                          is_error=True)
    if not 2 <= len(options) <= 4:
        return ToolResult("Give 2 to 4 options (the user can always type their own answer).", is_error=True)
    opts = [{"label": str(o.get("label", "")).strip(), "description": str(o.get("description", "")).strip()}
            for o in options]
    reply = await ctx.ask(question, opts, bool(multi_select))
    parts = []
    if reply.get("answers"):
        parts.append("The user chose: " + ", ".join(reply["answers"]))
    if reply.get("other", "").strip():
        parts.append("The user wrote: " + reply["other"].strip())
    return ToolResult("\n".join(parts) or "The user didn't answer (they may have stopped the chat).",
                      is_error=not parts)


# --- helper agents ---------------------------------------------------------------
async def delegate(ctx: ToolContext, task: str, read_only: bool = True) -> ToolResult:
    """Hand a self-contained task to a helper with a fresh context; returns its final answer."""
    if ctx.run_helper is None:
        return ToolResult("Helpers can't start helpers. Do this step yourself.", is_error=True)
    answer = await ctx.run_helper(task, bool(read_only))
    return ToolResult(f"Helper's answer:\n{answer}" if answer.strip() else "The helper finished without an answer.",
                      is_error=not answer.strip())


TOOLS = [
    Tool("delegate", "Give a self-contained side task (searching, reading many files, research) to a helper "
         "with a fresh, empty context, and get back only its answer. Keeps your own context small. Describe "
         "the task fully: the helper sees nothing of this chat. read_only (default true) means it can look but "
         "not change anything.",
         params(["task"], task=s("complete instructions for the helper"),
                read_only={"type": "boolean", "description": "default true"}), delegate),
    Tool("ask_user", "Ask the user a question when you need their decision or a missing detail. Give 2-4 short "
         "options; the user can also type their own answer. Don't ask what you can find out yourself.",
         params(["question", "options"], question=s("the question, ending with ?"),
                options={"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "object", "properties": {
                    "label": {"type": "string", "description": "1-5 words"},
                    "description": {"type": "string", "description": "what this choice means"}},
                    "required": ["label"]}},
                multi_select={"type": "boolean", "description": "let the user pick more than one"}),
         ask_user, read_only=True),
    Tool("run_command", "Run a PowerShell command on the user's PC (build, test, git, install, run scripts). "
         "Always asks the user first.",
         params(["command"], command=s("PowerShell command"), cwd=s("working folder (default Xyro Files)"),
                timeout_seconds=i("default 120"),
                background={"type": "boolean", "description": "run in the background (servers, watchers, long "
                            "builds); returns a job id"}), run_command),
    Tool("command_output", "Get new output from a background job, and whether it has finished.",
         params(["job_id"], job_id=s("job id from run_command")), command_output, read_only=True),
    Tool("stop_command", "Stop a background job.", params(["job_id"], job_id=s("job id")), stop_command),
    Tool("web_fetch", "Download a web page and return its text.",
         params(["url"], url=s("URL"), max_chars=i("default 20000")), web_fetch, read_only=True),
    Tool("web_search", "Search the web (DuckDuckGo). Returns titles, links and snippets.",
         params(["query"], query=s("search terms"), max_results=i("default 8")), web_search, read_only=True),
    Tool("todo_write", "Keep a visible to-do list for multi-step work. Send the WHOLE list each time; "
         "status is pending, in_progress or completed.",
         params(["todos"], todos={"type": "array", "items": {"type": "object", "properties": {
             "content": {"type": "string"}, "status": {"type": "string",
                                                       "enum": ["pending", "in_progress", "completed"]}},
             "required": ["content", "status"]}}), todo_write, read_only=True),
    Tool("load_skill", "Load the full instructions of a skill listed in your system prompt.",
         params(["name"], name=s("skill name")), load_skill, read_only=True),
    Tool("save_skill", "Create or update a skill (asks the user). Use the skill-creator skill first.",
         params(["name", "description", "body"], name=s("kebab-case name"),
                description=s("one line: what it does and WHEN to use it"), body=s("markdown instructions")),
         save_skill),
    Tool("remember", "Save a lasting fact about the user or their projects to long-term memory.",
         params(["fact"], fact=s("one fact")), remember),
    Tool("forget", "Remove memory lines containing this text.", params(["text"], text=s("text to match")), forget),
    Tool("submit_plan", "In planning mode: present your finished plan for the user's approval.",
         params(["plan"], plan=s("the plan, in markdown")), submit_plan, read_only=True),
]
