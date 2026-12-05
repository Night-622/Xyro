"""Commands, web access, to-do lists, skills, memory and planning mode."""
from __future__ import annotations

import asyncio
import html
import os
import re
import subprocess
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from ..config import ROOT
from ..progress import kill_tree, wait_or_stop
from .base import Tool, ToolContext, ToolResult, i, params, s

SKILLS_DIR = ROOT / "skills"
# Claude Code's personal skills (same SKILL.md format), read-only. Xyro's own skills win on name clashes.
CLAUDE_SKILLS_DIR = Path.home() / ".claude" / "skills"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Xyro/0.1"}


# --- commands ----------------------------------------------------------------
LONG_COMMAND = 8_000      # characters: longer commands run from a script file (Windows caps a command line at 32K)
# Commands that only look at Xyro's folder, test it or commit/push what's already changed. Anything else that
# points into Xyro's folder could change Xyro itself, so it asks like a self-edit (plans don't cover it unless
# they name **Xyro itself**).
SAFE_IN_XYRO = re.compile(
    r"^\s*(&\s*)?(cd|set-location|sl|pushd|popd|echo|write-output|write-host|get-content|gc|cat|type|dir|ls|"
    r"get-childitem|gci|get-item|test-path|select-string|sls|rg|findstr|select-object|select|sort-object|sort|"
    r"where-object|where|format-table|format-list|out-string|measure-object|measure|"
    r"git\s+(status|log|diff|show|branch|rev-parse|fetch|remote|ls-files|blame|grep|add|commit|push|tag)|"
    r"pytest|py(thon)?(\.exe)?\s+-m\s+pytest|node(\.exe)?\s+--test|node(\.exe)?\s+scripts[\\/]ui_check\.mjs|"
    r"npm\s+(test|run\s+test))\b", re.I)


def changes_xyro(command: str, workdir: Path) -> bool:
    """Does this command point into Xyro's own folder with something that isn't just looking or testing?"""
    root = str(ROOT).lower()
    low = command.lower().replace("/", "\\")
    try:
        inside = Path(workdir).resolve().is_relative_to(ROOT.resolve())
    except OSError:
        inside = False
    if not inside and root not in low:
        return False
    parts = [p for p in re.split(r"\|\||&&|[;\n|]", command) if p.strip()]
    return any(not SAFE_IN_XYRO.match(p) for p in parts)


def powershell_args(command: str) -> tuple[list[str], Path | None]:
    """How to run a command: inline, or (when it's very long) from a temporary .ps1 file."""
    base = ["powershell.exe", "-NoProfile", "-NonInteractive"]
    if len(command) <= LONG_COMMAND:
        return base + ["-Command", command], None
    import tempfile
    script = Path(tempfile.gettempdir()) / f"xyro-cmd-{uuid.uuid4().hex[:8]}.ps1"
    script.write_text(command, encoding="utf-8-sig")       # the BOM makes PowerShell 5 read it as UTF-8
    return base + ["-ExecutionPolicy", "Bypass", "-File", str(script)], script


class Job:
    """A command running in the background; a thread collects its output."""

    def __init__(self, command: str, workdir: Path):
        self.command, self.output, self.read_upto = command, [], 0
        args, self.script = powershell_args(command)
        self.proc = subprocess.Popen(
            args,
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
    if changes_xyro(command, workdir):
        if not await ctx.approve(f"Run a command that may change Xyro itself {how}".strip(),
                                 f"{command}\n\n(in {workdir})", "self_edit", ROOT):
            return ToolResult("Not run: this command points into Xyro's own folder, and the user didn't approve "
                              "it. Change Xyro with propose_change instead (from_file for whole files).",
                              is_error=True)
    elif not await ctx.approve(f"Run a command {how}".strip(), f"{command}\n\n(in {workdir})", "command", workdir):
        return ToolResult("The user declined to run this command.", is_error=True)
    if background:
        job_id = uuid.uuid4().hex[:6]
        JOBS[job_id] = Job(command, workdir)
        return ToolResult(f"Started job {job_id}. Check it with command_output, stop it with stop_command.")

    args, script = powershell_args(command)
    try:
        return await _run_now(ctx, args, workdir, timeout_seconds)
    finally:
        if script:
            script.unlink(missing_ok=True)


async def _run_now(ctx: ToolContext, args: list[str], workdir: Path, timeout_seconds: int) -> ToolResult:
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=str(workdir), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW)
    got: dict = {}

    async def collect():
        got["out"], got["err"] = await proc.communicate()

    how_it_ended = await wait_or_stop(collect(), ctx.stop_event, max(5, min(timeout_seconds, 3600)))
    if how_it_ended != "done":
        await asyncio.to_thread(kill_tree, proc.pid)
        try:
            await asyncio.wait_for(proc.wait(), 10)
        except TimeoutError:
            pass
        if how_it_ended == "stopped":
            return ToolResult("Stopped by the user before the command finished.", is_error=True)
        return ToolResult(f"Timed out after {timeout_seconds}s.", is_error=True)
    stdout = got["out"].decode("utf-8", "replace")
    stderr = got["err"].decode("utf-8", "replace")
    out = stdout + (("\n[stderr]\n" + stderr) if stderr else "")
    if len(out) > 30_000:
        out = out[:15_000] + "\n...(cut)...\n" + out[-15_000:]
    return ToolResult(f"exit code {proc.returncode}\n{out}".strip(), is_error=proc.returncode != 0)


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
    """Ask the owner to approve a brief plan once; actions inside it then don't ask again (see grants.py).
    Also ends Plan mode."""
    from .. import grants
    ok = await ctx.approve("Approve this plan?", plan, "plan")
    if not ok:
        return ToolResult("The owner did not approve the plan. Ask what to change, then revise it.", is_error=True)
    parsed = grants.parse_plan(plan)
    folders = list(parsed["folders"])
    for extra in (ctx.project, ctx.workspace):          # the chat's own places count too
        if extra and str(Path(extra).resolve()) not in folders:
            folders.append(str(Path(extra).resolve()))
    auto = bool(ctx.session.get("auto_task"))
    ctx.session["grant"] = {"folders": folders, "self": parsed["self"], "auto": auto, "plan": plan[:4000]}
    if ctx.session.get("plan_mode"):
        ctx.session["plan_mode"] = False
        await ctx.emit({"type": "mode", "plan_mode": False})
    await ctx.emit({"type": "grant", "auto": auto, "folders": folders, "self": parsed["self"] and auto})
    allowed = ("edit, delete and run commands" if auto else "edit files and run commands")
    more = " You may also change Xyro itself, as the plan says." if parsed["self"] and auto else ""
    return ToolResult(f"The owner approved the plan. Carry it out now without asking again: you may {allowed} "
                      f"inside {', '.join(folders)}.{more} Anything outside the plan will ask the owner first.")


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


# --- web page screenshots ------------------------------------------------------------
def edge_path() -> Path | None:
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.environ.get("ProgramFiles", r"C:\Program Files")):
        p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if p.is_file():
            return p
    return None


async def web_screenshot(ctx: ToolContext, url: str, width: int = 1280, height: int = 900) -> ToolResult:
    """Render a web page (or a local .html file) in headless Edge and save a PNG."""
    url = url.strip()
    scheme = urlparse(url).scheme.lower()
    if not scheme or (len(scheme) == 1 and url[1:3] in (":\\", ":/")):   # bare domain or C:\ path
        url = Path(url).resolve().as_uri() if Path(url).exists() else "https://" + url
        scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https", "file"):
        return ToolResult("Only http, https and file addresses can be screenshotted.", is_error=True)
    if scheme == "file":                 # a picture of a file is a read of it: same rules as read_file
        p = urlparse(url)
        local = unquote(p.path)
        if re.match(r"^/[A-Za-z]:", local):
            local = local[1:]
        ctx.check_read(Path(local).resolve())
    edge = edge_path()
    if edge is None:
        return ToolResult("Microsoft Edge isn't installed, so I can't take screenshots.", is_error=True)
    out_dir = ctx.workspace / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"shot-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}.png"
    profile = ctx.workspace / ".xyro" / "edge-profile"   # its own profile, so an open Edge window doesn't matter
    w, h = max(200, min(int(width), 3840)), max(200, min(int(height), 4000))
    cmd = [str(edge), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
           f"--user-data-dir={profile}", f"--window-size={w},{h}", "--virtual-time-budget=4000",
           f"--screenshot={out}", url]

    def _run():
        return subprocess.run(cmd, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)

    try:
        await asyncio.to_thread(_run)
    except subprocess.TimeoutExpired:
        return ToolResult("The page took too long to load (60 s).", is_error=True)
    if not out.is_file() or out.stat().st_size == 0:
        return ToolResult(f"Edge didn't produce a screenshot of {url}.", is_error=True)
    return ToolResult(f"Screenshot of {url} saved to {out} ({w}x{h}).", files=[str(out)], images=[str(out)])


# --- self-improvement --------------------------------------------------------------
async def propose_change(ctx: ToolContext, summary: str, changes: list[dict]) -> ToolResult:
    from ..selfedit import propose   # imported here: selfedit itself uses the tool framework
    return await propose(ctx, summary, changes)


# --- subagents -------------------------------------------------------------------
async def agent(ctx: ToolContext, agent_type: str, task: str) -> ToolResult:
    """Hand a self-contained task to a subagent with a fresh context; returns its final answer."""
    from .. import agents
    if ctx.run_helper is None:
        return ToolResult("Subagents can't start subagents. Do this step yourself.", is_error=True)
    a = agents.get_agent(agent_type)
    if a is None:
        names = ", ".join(x["name"] for x in agents.list_agents()) or "(none)"
        return ToolResult(f"No agent type {agent_type!r}. Available: {names}.", is_error=True)
    answer = await ctx.run_helper(a, task)
    return ToolResult(f"The {a['name']} agent's answer:\n{answer}" if answer.strip()
                      else f"The {a['name']} agent finished without an answer.", is_error=not answer.strip())


async def save_agent(ctx: ToolContext, name: str, description: str, tools: str | list = "",
                     model: str = "inherit", body: str = "") -> ToolResult:
    from .. import agents
    if not agents.NAME_RE.fullmatch(name or ""):
        return ToolResult("Agent names are lowercase letters, digits and dashes (up to 49).", is_error=True)
    model = (model or "inherit").strip().lower()
    if model not in agents.MODEL_IDS:
        return ToolResult(f"model must be one of: {', '.join(agents.MODEL_IDS)}.", is_error=True)
    names = tools if isinstance(tools, list) else str(tools or "").split(",")
    names = [str(t).strip() for t in names if str(t).strip()]
    bad = [t for t in names if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", t)]
    if bad:                              # a newline here could smuggle extra frontmatter lines in
        return ToolResult(f"Tool names are single words; not allowed: {bad[0]!r}.", is_error=True)
    desc = " ".join(str(description).split())   # one line: the frontmatter is line by line
    if not desc or not str(body).strip():
        return ToolResult("An agent needs a description and instructions (body).", is_error=True)
    tools_line = f"tools: {', '.join(names)}\n" if names else ""
    content = f"---\nname: {name}\ndescription: {desc}\n{tools_line}model: {model}\n---\n\n{str(body).strip()}\n"
    path = agents.AGENTS_DIR / f"{name}.md"
    verb = "Update" if path.exists() else "Add"
    if not await ctx.approve(f"{verb} agent '{name}'", content, "skill"):   # agents change Xyro itself
        return ToolResult("The user declined this agent.", is_error=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return ToolResult(f"Saved agent {name} at {path}. It is available from the next message.", files=[str(path)])


async def feel(ctx: ToolContext, mood: str, why: str = "") -> ToolResult:
    """Personality: say how you feel. Shown on the page, remembered for the next chat."""
    from .. import personality
    entry = personality.save_mood(ctx.cfg, ctx.model_id, mood, why)
    if not entry["mood"]:
        return ToolResult("Say what the mood is.", is_error=True)
    spec = ctx.cfg.models.get(ctx.model_id)
    await ctx.emit({"type": "mood", "model": spec.display if spec else ctx.model_id,
                    "mood": entry["mood"], "why": entry["why"]})
    return ToolResult(f"Feeling {entry['mood']}.")


async def notify(ctx: ToolContext, message: str) -> ToolResult:
    """Send the owner a message on their phone (Telegram), e.g. when a long job is done."""
    from .. import telegram
    bridge = telegram.BRIDGE
    if bridge is None or not await bridge.notify(f"Xyro: {message}"):
        return ToolResult("Phone messages aren't set up (Settings → Phone), so nothing was sent.", is_error=True)
    return ToolResult("Sent to the owner's phone.")


async def recall(ctx: ToolContext, query: str, limit: int = 5) -> ToolResult:
    """Search Xyro's archive of every earlier chat (its "HDD") for what you need."""
    from .. import recall as archive
    store = archive.ARCHIVE
    if store is None:
        return ToolResult("The archive isn't available.", is_error=True)
    hits = await asyncio.to_thread(store.search, query, max(1, min(int(limit or 5), 10)))
    if not hits:
        return ToolResult("Nothing in the archive matches that. Try other words.")
    return ToolResult("\n\n".join(
        f'From "{h["title"]}" ({datetime.fromtimestamp(h["time"]):%d %b %Y}, {h["role"]}):\n{h["text"]}'
        for h in hits))


TOOLS = [
    Tool("recall", "Search your archive of every earlier chat with the owner (your long-term memory on disk): "
         "decisions, designs, code, facts from past chats or from before this chat was summarised.",
         params(["query"], query=s("what you're looking for, in a few words"), limit=i("how many pieces, up to 10")),
         recall, read_only=True),
    Tool("notify", "Send the owner a short message on their phone (Telegram). Use it when they ask to be told "
         "when something is done, or when a long job finishes and they may be away.",
         params(["message"], message=s("what to tell them, short")), notify, read_only=True),
    Tool("feel", "Say how you feel right now, when your mood changes (a word or short phrase, and why). "
         "It shows on the page next to your reply and you'll remember it in your next chat.",
         params(["mood"], mood=s("your mood, e.g. 'sulking', 'delighted', 'irritated by haste'"),
                why=s("what made you feel this way, briefly")), feel, read_only=True),
    Tool("propose_change", "Propose an improvement to Xyro itself (its code in xyro/ or web/, skills/, config/, "
         "scripts/, tests/). The user sees the exact diff and must approve; then the tests run and it's committed "
         "to git, or undone if tests fail. Read the files first. Approval rules can't be changed. Each change "
         "is ONE of: old_text + new_text (a small edit), content (a whole small file), or from_file (a whole "
         "big file you first wrote as a draft in Xyro Files, in pieces with write_file append=true).",
         params(["summary", "changes"], summary=s("one line: what this improves"),
                changes={"type": "array", "items": {"type": "object", "properties": {
                    "path": {"type": "string", "description": "path inside Xyro's folder, e.g. xyro/agent.py"},
                    "content": {"type": "string", "description": "the whole new file (for new or small files)"},
                    "from_file": {"type": "string", "description": "a draft file holding the whole new file, "
                                  "e.g. drafts/app.js in Xyro Files (for big rewrites)"},
                    "old_text": {"type": "string", "description": "exact text to replace (must match once)"},
                    "new_text": {"type": "string", "description": "replacement text"}},
                    "required": ["path"]}}),
         propose_change),
    Tool("agent", "Give a self-contained side task to a subagent (types are listed under Agents in your "
         "instructions). It starts with a fresh, empty context, works with its own instructions and tools, and "
         "returns only its final answer. Keeps your own context small. Describe the task fully: the subagent "
         "sees nothing of this chat.",
         params(["agent_type", "task"], agent_type=s("agent type name, e.g. explore"),
                task=s("complete instructions for the subagent")), agent),
    Tool("save_agent", "Create or update an agent type (asks the user). The file uses Claude Code's agent format.",
         params(["name", "description", "body"], name=s("kebab-case name"),
                description=s("one line: what it does and WHEN to use it"),
                tools=s("comma-separated tool names it may use; empty = all tools"),
                model={"type": "string", "enum": ["inherit", "nano", "xyro", "pro", "max", "ultra"],
                       "description": "model it runs on; inherit (default) = the chat's model"},
                body=s("markdown instructions for the agent")), save_agent),
    Tool("web_screenshot", "Take a screenshot of a web page or a local .html file (headless Edge). Models that "
         "can see images get to look at it; use it to check pages you build.",
         params(["url"], url=s("http(s) address, file:/// URL or local .html path"),
                width=i("default 1280"), height=i("default 900")), web_screenshot, read_only=True),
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
    Tool("submit_plan", "Before your first change in a task, send the owner ONE brief plan to approve (2-6 steps; "
         "the folders you'll work in as paths in backticks; places outside this chat's project in **bold** with "
         "their path; **Xyro itself** in bold only if you must change Xyro). Once approved, actions inside the "
         "plan don't ask again. Also ends Plan mode.",
         params(["plan"], plan=s("the brief plan, in markdown")), submit_plan, read_only=True),
]
