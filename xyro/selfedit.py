"""Xyro improving itself — only with the user's approval.

A proposal is a set of file changes plus a summary. The user sees the exact diff and must click
Approve (never "always allow"). Then the change is applied, the tests run, and it is committed to
git as "Xyro self-edit: <summary>". If the tests fail, every touched file is put back. Rollback
reverts the latest self-edit commit.

This file, the tool framework (tools/base.py) and the approval code in server.py are protected:
Xyro can never change the rules that make it ask.
"""
from __future__ import annotations

import asyncio
import difflib
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

from .config import ROOT
from .tools.base import ToolContext, ToolResult

ALLOWED_DIRS = ("xyro", "web", "skills", "config", "scripts", "tests")
PROTECTED_FILES = {"xyro/selfedit.py", "xyro/tools/base.py"}   # compared in lower case (NTFS ignores case)
MAX_DIFF = 400_000  # characters: the approval card scrolls; past this the owner can't really review it
BLOCK_START, BLOCK_END = "# --- approvals (protected) ---", "# --- end approvals ---"
PREFIX = "Xyro self-edit: "


def _protected_block(text: str | None) -> tuple[str, ...] | None:
    """Every protected block in a file (there can be several), or None if it has none."""
    if text is None:
        return None
    blocks = tuple(re.findall(re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END), text, re.S))
    return blocks or None


def check_change(rel_path: str, old: str | None, new: str) -> str | None:
    """Why this change isn't allowed, or None if it may be proposed."""
    p = PurePosixPath(rel_path.replace("\\", "/"))
    if p.is_absolute() or ":" in rel_path or ".." in p.parts or not p.parts:
        return f"{rel_path}: use a path inside Xyro's folder, like xyro/agent.py"
    if any(part != part.rstrip(". ") or "~" in part for part in p.parts):
        return f"{rel_path}: unusual path (trailing dot or space, or a ~ short name); use the plain name"
    if p.parts[0].lower() not in ALLOWED_DIRS:
        return f"{rel_path}: self-edits may only touch {', '.join(d + '/' for d in ALLOWED_DIRS)}"
    if str(p).lower() in PROTECTED_FILES:
        return f"{rel_path} is protected: it holds the approval rules"
    old_block = _protected_block(old)
    if old_block is not None and _protected_block(new) != old_block:
        return f"{rel_path}: the approvals block is protected and must stay exactly as it is"
    return None


def _read(f: Path) -> str | None:
    """Exact file text, line endings untouched (so restoring gives back the same bytes)."""
    return f.read_bytes().decode("utf-8") if f.is_file() else None


def _write(f: Path, text: str) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text.encode("utf-8"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _new_contents(repo: Path, changes: list[dict]) -> tuple[dict[str, tuple[str | None, str]], str | None]:
    """{rel_path: (old or None, new)} for every change, or an error."""
    out: dict[str, tuple[str | None, str]] = {}
    for ch in changes:
        rel = str(ch.get("path", "")).replace("\\", "/").strip()
        try:                                      # a full path inside Xyro's folder becomes relative
            rel = Path(rel).resolve().relative_to(repo.resolve()).as_posix() if Path(rel).is_absolute() else rel
        except ValueError:
            pass                                  # outside Xyro: check_change refuses it below
        reason = check_change(rel, None, "")
        if reason:
            return {}, reason
        try:                                      # the real on-disk name: SELFEDIT.py -> selfedit.py
            rel = (repo / rel).resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            return {}, f"{rel}: resolves outside Xyro's folder"
        f = repo / rel
        old = out[rel][1] if rel in out else _read(f)
        if "content" not in ch and "old_text" not in ch and "new_text" in ch:
            # "new_text" alone: the whole new file, if that's clearly what it is (a new file, or about as
            # long as the old one). A short snippet alone is ambiguous: say what's missing instead.
            if old is None or len(str(ch["new_text"])) >= len(old) // 2:
                ch = {**ch, "content": ch["new_text"]}
            else:
                return {}, (f"{rel}: new_text without old_text. To replace part of the file give old_text (the "
                            "exact text to replace) too; to replace the whole file use content or from_file.")
        if "content" in ch:
            new = str(ch["content"])
        elif "old_text" in ch:
            if old is None:
                return {}, f"{rel} doesn't exist; give its full content instead."
            find, repl = str(ch["old_text"]), str(ch.get("new_text", ""))
            if "\r\n" in old:                                   # match whatever line endings the file uses
                find = find.replace("\r\n", "\n").replace("\n", "\r\n")
                repl = repl.replace("\r\n", "\n").replace("\n", "\r\n")
            n = old.count(find)
            if n != 1:
                return {}, f"{rel}: old_text must match exactly once (found {n}). Read the file again."
            new = old.replace(find, repl, 1)
        else:
            got = ", ".join(sorted(k for k in ch if k != "path")) or "nothing"
            return {}, (f"{rel}: give content (whole file), from_file (a draft file you wrote), or old_text and "
                        f"new_text (got: {got}).")
        first_old = out[rel][0] if rel in out else old
        reason = check_change(rel, first_old, new)
        if reason:
            return {}, reason
        out[rel] = (first_old, new)
    return out, None


def _drafts_read(ctx: ToolContext, changes: list[dict]) -> tuple[list[dict], str | None]:
    """from_file: the new file was written as a draft (in Xyro Files, maybe in pieces); use its text as content.
    This is how big rewrites get in without one huge tool call that can be cut off."""
    out = []
    for ch in changes:
        if ch.get("from_file") and "content" not in ch:
            try:
                p = ctx.resolve(str(ch["from_file"]))
                ctx.check_read(p)
                ch = {**ch, "content": p.read_bytes().decode("utf-8")}
            except FileNotFoundError:
                return [], f"from_file {ch['from_file']}: no such file. Write the draft first with write_file."
            except UnicodeDecodeError:
                return [], f"from_file {ch['from_file']}: not UTF-8 text."
            except Exception as e:
                return [], f"from_file {ch['from_file']}: {e}"
            ch.pop("from_file", None)
        out.append(ch)
    return out, None


def _diff(files: dict[str, tuple[str | None, str]]) -> str:
    parts = []
    for rel, (old, new) in files.items():
        parts += difflib.unified_diff((old or "").splitlines(keepends=True), new.splitlines(keepends=True),
                                      fromfile=f"a/{rel}" if old is not None else "/dev/null", tofile=f"b/{rel}")
    text = "".join(parts)
    return text


async def propose(ctx: ToolContext, summary: str, changes: list[dict], repo: Path = ROOT,
                  test_cmd: list[str] | None = None) -> ToolResult:
    if not changes:
        return ToolResult("No changes given.", is_error=True)
    if not isinstance(changes, list) or not all(isinstance(c, dict) for c in changes):
        return ToolResult("changes must be a list of objects like {\"path\": ..., \"old_text\": ..., "
                          "\"new_text\": ...}.", is_error=True)
    changes, err = _drafts_read(ctx, changes)
    if err:
        return ToolResult(f"Not proposed: {err}", is_error=True)
    files, err = _new_contents(repo, changes)
    if err:
        return ToolResult(f"Not proposed: {err}", is_error=True)
    summary = " ".join(summary.split())[:120] or "improvement"
    dirty = [rel for rel, (old, _) in files.items()
             if old is not None and _git(repo, "diff", "--quiet", "HEAD", "--", rel).returncode != 0]
    if dirty:  # committing them would sweep the user's own unsaved edits into the self-edit
        return ToolResult(f"Not proposed: {', '.join(dirty)} has uncommitted changes by the user. "
                          "Ask them to commit or discard those first.", is_error=True)
    diff = _diff(files)
    if len(diff) > MAX_DIFF:
        return ToolResult(f"Not proposed: the diff is {len(diff):,} characters, too long to show in full. "
                          "Split it into smaller changes.", is_error=True)
    if not await ctx.approve(f"Change Xyro itself: {summary}", diff, "self_edit"):
        return ToolResult("The user declined this change to Xyro. Nothing was changed.", is_error=True)

    paths, done, out = list(files), False, ""
    try:
        for rel, (_, new) in files.items():                  # apply
            _write(repo / rel, new)
        cmd = test_cmd or [sys.executable, "-m", "pytest", "-q"]
        try:
            t = await asyncio.to_thread(subprocess.run, cmd, cwd=repo, capture_output=True, text=True,
                                        encoding="utf-8", errors="replace", timeout=300,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ok, out = t.returncode == 0, (t.stdout + t.stderr)
        except subprocess.TimeoutExpired:
            ok, out = False, "The tests took longer than 5 minutes."
        if not ok:
            return ToolResult(f"The tests failed, so the change was undone. Test output (end):\n{out[-3000:]}",
                              is_error=True)
        _git(repo, "add", "--", *paths)
        c = _git(repo, "commit", "-q", "-m", PREFIX + summary, "--only", "--", *paths)
        if c.returncode != 0:
            _git(repo, "reset", "-q", "--", *paths)
            return ToolResult(f"The git commit failed, so the change was undone: {c.stderr.strip()}",
                              is_error=True)
        done = True
    finally:
        if not done:                                         # any failure: put everything back
            _restore(repo, files)
    python = any(p.endswith(".py") for p in paths)
    return ToolResult(f"Applied and committed: {PREFIX}{summary}. Tests passed."
                      + (" Restart Xyro (button in the sidebar) to load the new Python code." if python else ""),
                      files=[str(repo / p) for p in paths])


def _restore(repo: Path, files: dict[str, tuple[str | None, str]]) -> None:
    for rel, (old, _) in files.items():
        f = repo / rel
        if old is None:
            f.unlink(missing_ok=True)
            for parent in f.parents:                         # remove folders the change created
                if parent == repo or not parent.exists() or any(parent.iterdir()):
                    break
                parent.rmdir()
        else:
            _write(f, old)


def rollback(repo: Path = ROOT) -> str:
    """Revert the latest self-edit, if it's the newest commit."""
    head = _git(repo, "log", "-1", "--format=%s").stdout.strip()
    if not head.startswith(PREFIX):
        return f"Nothing to roll back: the newest commit isn't a self-edit ({head!r})."
    r = _git(repo, "revert", "--no-edit", "HEAD")
    if r.returncode != 0:
        _git(repo, "revert", "--abort")
        return f"Couldn't roll back: {r.stderr.strip() or r.stdout.strip()}"
    return f"Rolled back: {head}"
