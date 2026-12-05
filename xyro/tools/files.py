"""File tools: read, write, edit, list, search, folders, move, copy, delete, zip, unzip."""
from __future__ import annotations

import base64
import fnmatch
import re
import shutil
import zipfile
from pathlib import Path

from .base import Refused, Tool, ToolContext, ToolResult, b, i, params, s

MAX_READ = 200_000          # characters returned by read_file
TEXT_EXTS = None            # anything that decodes as UTF-8 is treated as text
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", ".cache", ".xyro"}   # .xyro: Xyro's private data


async def read_file(ctx: ToolContext, path: str, offset: int = 1, limit: int = 2000) -> ToolResult:
    ctx.check_read(ctx.resolve(path))
    p = ctx.resolve(path)
    if not p.exists():
        return ToolResult(f"No such file: {p}", is_error=True)
    if p.is_dir():
        return ToolResult(f"{p} is a folder; use list_files.", is_error=True)
    if p.suffix.lower() in IMAGE_EXTS:
        return ToolResult(f"Image {p.name} ({p.stat().st_size:,} bytes) is attached for you to look at.",
                          files=[str(p)], images=[str(p)])
    data = p.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return ToolResult(f"{p} is a binary file ({len(data):,} bytes). "
                          f"First bytes (base64): {base64.b64encode(data[:96]).decode()}")
    lines = text.splitlines()
    start = max(offset, 1) - 1
    chunk = lines[start:start + limit]
    out = "\n".join(f"{n:>6}\t{line}" for n, line in enumerate(chunk, start + 1))
    if len(out) > MAX_READ:
        out = out[:MAX_READ] + "\n... (cut off; read a smaller range with offset/limit)"
    more = f"\n({len(lines) - start - len(chunk)} more lines)" if start + len(chunk) < len(lines) else ""
    return ToolResult(out + more if out else "(empty file)")


async def write_file(ctx: ToolContext, path: str, content: str, append: bool = False) -> ToolResult:
    p = ctx.resolve(path)
    if not await ctx.allow_write(p, "Write file"):
        return ToolResult("The user declined this write.", is_error=True)
    await ctx.save_checkpoint(p)
    existed = p.exists()
    p.parent.mkdir(parents=True, exist_ok=True)
    if append and existed:              # a long file written in pieces: each call adds the next piece
        with open(p, "a", encoding="utf-8", newline="") as f:
            f.write(content)
        return ToolResult(f"Added {len(content):,} characters to {p} (now {p.stat().st_size:,} bytes).",
                          files=[str(p)])
    p.write_text(content, encoding="utf-8", newline="")
    return ToolResult(f"{'Overwrote' if existed else 'Created'} {p} ({len(content):,} characters).", files=[str(p)])


async def write_binary(ctx: ToolContext, path: str, base64_data: str) -> ToolResult:
    p = ctx.resolve(path)
    if not await ctx.allow_write(p, "Write file"):
        return ToolResult("The user declined this write.", is_error=True)
    await ctx.save_checkpoint(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(base64.b64decode(base64_data))
    return ToolResult(f"Wrote {p} ({p.stat().st_size:,} bytes).", files=[str(p)])


async def edit_file(ctx: ToolContext, path: str, old_text: str, new_text: str, replace_all: bool = False) -> ToolResult:
    p = ctx.resolve(path)
    if not p.is_file():
        return ToolResult(f"No such file: {p}", is_error=True)
    text = p.read_text(encoding="utf-8")
    count = text.count(old_text)
    if count == 0:
        return ToolResult("old_text was not found. Read the file again and copy the text exactly.", is_error=True)
    if count > 1 and not replace_all:
        return ToolResult(f"old_text appears {count} times. Add more surrounding text, or set replace_all.",
                          is_error=True)
    if not await ctx.allow_write(p, "Edit file"):
        return ToolResult("The user declined this edit.", is_error=True)
    await ctx.save_checkpoint(p)
    p.write_text(text.replace(old_text, new_text) if replace_all else text.replace(old_text, new_text, 1),
                 encoding="utf-8", newline="")
    return ToolResult(f"Edited {p} ({count if replace_all else 1} replacement).", files=[str(p)])


async def list_files(ctx: ToolContext, path: str = ".", pattern: str = "*", recursive: bool = False) -> ToolResult:
    root = ctx.resolve(path)
    if not root.is_dir():
        return ToolResult(f"No such folder: {root}", is_error=True)
    it = root.rglob(pattern) if recursive else root.glob(pattern)
    rows = []
    for p in it:
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        rel = p.relative_to(root)
        rows.append(f"{rel}{'/' if p.is_dir() else ''}\t{'' if p.is_dir() else f'{p.stat().st_size:,} B'}")
        if len(rows) >= 500:
            rows.append("... (more than 500 entries; narrow the pattern)")
            break
    return ToolResult(f"{root}\n" + ("\n".join(sorted(rows)) if rows else "(empty)"))


async def search_files(ctx: ToolContext, pattern: str, path: str = ".", glob: str = "*",
                       ignore_case: bool = True) -> ToolResult:
    root = ctx.resolve(path)
    try:
        rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as e:
        return ToolResult(f"Bad regular expression: {e}", is_error=True)
    hits = []
    files = [root] if root.is_file() else root.rglob("*")
    for f in files:
        if not f.is_file() or not fnmatch.fnmatch(f.name, glob):
            continue
        if any(part in SKIP_DIRS for part in f.parts) or f.stat().st_size > 5_000_000:
            continue
        try:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{f}:{n}: {line.strip()[:200]}")
                    if len(hits) >= 300:
                        return ToolResult("\n".join(hits) + "\n... (stopped at 300 matches)")
        except (UnicodeDecodeError, OSError):
            continue
    return ToolResult("\n".join(hits) if hits else "No matches.")


async def glob_files(ctx: ToolContext, pattern: str, path: str = ".") -> ToolResult:
    """Find files by name pattern (e.g. **/*.lua), newest first."""
    root = ctx.resolve(path)
    if not root.is_dir():
        return ToolResult(f"No such folder: {root}", is_error=True)
    found = []
    for p in root.glob(pattern):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            found.append((p.stat().st_mtime, p))
    found.sort(key=lambda x: x[0], reverse=True)
    lines = [str(p) for _, p in found[:300]]
    if len(found) > 300:
        lines.append(f"... ({len(found) - 300} more; narrow the pattern)")
    return ToolResult("\n".join(lines) if lines else f"No files match {pattern!r} in {root}.")


async def make_folder(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.resolve(path)
    if not await ctx.allow_write(p, "Create folder"):
        return ToolResult("The user declined.", is_error=True)
    if not p.exists():                       # an existing folder doesn't change
        await ctx.save_checkpoint(p)
    p.mkdir(parents=True, exist_ok=True)
    return ToolResult(f"Folder ready: {p}")


async def move_path(ctx: ToolContext, source: str, destination: str) -> ToolResult:
    src, dst = ctx.resolve(source), ctx.resolve(destination)
    if not src.exists():
        return ToolResult(f"No such file or folder: {src}", is_error=True)
    for p in (src, dst):
        reason = ctx.off_limits(p)
        if reason:
            raise Refused(reason)
    if not (ctx.in_workspace(src) and ctx.in_workspace(dst)):
        if not await ctx.approve("Move outside Xyro Files", f"{src}\n→ {dst}", "write", dst):
            return ToolResult("The user declined.", is_error=True)
    await ctx.save_checkpoint(src)
    await ctx.save_checkpoint(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return ToolResult(f"Moved {src} → {dst}", files=[str(dst)] if dst.is_file() else [])


async def copy_path(ctx: ToolContext, source: str, destination: str) -> ToolResult:
    src, dst = ctx.resolve(source), ctx.resolve(destination)
    ctx.check_read(src)
    if not src.exists():
        return ToolResult(f"No such file or folder: {src}", is_error=True)
    if not await ctx.allow_write(dst, "Copy"):
        return ToolResult("The user declined.", is_error=True)
    await ctx.save_checkpoint(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)
    return ToolResult(f"Copied {src} → {dst}", files=[str(dst)] if dst.is_file() else [])


async def delete_path(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.resolve(path)
    if not p.exists():
        return ToolResult(f"No such file or folder: {p}", is_error=True)
    reason = ctx.off_limits(p)
    if reason:
        raise Refused(reason)
    what = "folder and everything in it" if p.is_dir() else "file"
    if not await ctx.approve(f"Delete {what}", str(p), "delete", p):  # asks unless an approved /auto plan covers it
        return ToolResult("The user declined the delete.", is_error=True)
    await ctx.save_checkpoint(p)
    shutil.rmtree(p) if p.is_dir() else p.unlink()
    return ToolResult(f"Deleted {p}")


async def zip_create(ctx: ToolContext, sources: list[str], zip_path: str) -> ToolResult:
    out = ctx.resolve(zip_path if zip_path.lower().endswith(".zip") else zip_path + ".zip")
    if not await ctx.allow_write(out, "Create zip"):
        return ToolResult("The user declined.", is_error=True)
    await ctx.save_checkpoint(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src in sources:
            sp = ctx.resolve(src)
            ctx.check_read(sp)
            if sp.is_dir():
                for f in sp.rglob("*"):
                    if any(part in SKIP_DIRS - {".git", "node_modules", ".venv"} for part in f.relative_to(sp).parts):
                        continue                          # never Xyro's private data, caches or __pycache__
                    if f.is_file() and f != out:
                        z.write(f, Path(sp.name) / f.relative_to(sp)); n += 1
            elif sp.is_file():
                z.write(sp, sp.name); n += 1
            else:
                return ToolResult(f"No such file or folder: {sp}", is_error=True)
    return ToolResult(f"Created {out} with {n} files ({out.stat().st_size:,} bytes).", files=[str(out)])


async def zip_extract(ctx: ToolContext, zip_path: str, destination: str = "") -> ToolResult:
    zp = ctx.resolve(zip_path)
    if not zp.is_file():
        return ToolResult(f"No such zip: {zp}", is_error=True)
    dest = ctx.resolve(destination) if destination else zp.with_suffix("")
    if not await ctx.allow_write(dest, "Extract zip"):
        return ToolResult("The user declined.", is_error=True)
    with zipfile.ZipFile(zp) as z:
        for m in z.namelist():                        # refuse paths that escape the destination
            target = (dest / m).resolve()
            if dest.resolve() not in target.parents and target != dest.resolve():
                return ToolResult(f"Refused: {m} would be written outside {dest}.", is_error=True)
        await ctx.save_checkpoint(dest)
        z.extractall(dest)
        n = len(z.namelist())
    return ToolResult(f"Extracted {n} entries to {dest}")


TOOLS = [
    Tool("read_file", "Read a text file (with line numbers), or look at an image. Relative paths are in Xyro Files.",
         params(["path"], path=s("file path"), offset=i("first line, from 1"), limit=i("max lines")),
         read_file, read_only=True),
    Tool("write_file", "Create or overwrite a text file of any type (code, docs, csv, html, lua, json...). "
         "Parent folders are created. Writing outside Xyro Files asks the user.",
         params(["path", "content"], path=s("file path"),
                content=s("full file contents (or the next piece, with append)"),
                append=b("add content to the end of the file instead of replacing it: for long files, write "
                         "the first piece normally, then the rest with append=true, each under ~8,000 "
                         "characters")), write_file),
    Tool("write_binary", "Write a binary file from base64 data.",
         params(["path", "base64_data"], path=s("file path"), base64_data=s("base64 bytes")), write_binary),
    Tool("edit_file", "Replace exact text in a file. old_text must match exactly once unless replace_all.",
         params(["path", "old_text", "new_text"], path=s("file path"), old_text=s("exact text to find"),
                new_text=s("replacement"), replace_all=b("replace every match")), edit_file),
    Tool("list_files", "List files in a folder, optionally recursive, with a glob pattern.",
         params([], path=s("folder"), pattern=s("glob, e.g. *.lua"), recursive=b("include subfolders")),
         list_files, read_only=True),
    Tool("search_files", "Search file contents with a regular expression.",
         params(["pattern"], pattern=s("regex"), path=s("file or folder"), glob=s("file name filter"),
                ignore_case=b("ignore case")), search_files, read_only=True),
    Tool("glob_files", "Find files by name pattern, newest first. Use ** for any folder depth, e.g. **/*.lua.",
         params(["pattern"], pattern=s("glob pattern"), path=s("folder to search (default Xyro Files)")),
         glob_files, read_only=True),
    Tool("make_folder", "Create a folder (and parents).", params(["path"], path=s("folder path")), make_folder),
    Tool("move_path", "Move or rename a file or folder.",
         params(["source", "destination"], source=s("from"), destination=s("to")), move_path),
    Tool("copy_path", "Copy a file or folder.",
         params(["source", "destination"], source=s("from"), destination=s("to")), copy_path),
    Tool("delete_path", "Delete a file or folder. Always asks the user first.",
         params(["path"], path=s("what to delete")), delete_path),
    Tool("zip_create", "Make a .zip from files and/or folders.",
         params(["sources", "zip_path"], sources={"type": "array", "items": {"type": "string"},
                "description": "files or folders to include"}, zip_path=s("output .zip path")), zip_create),
    Tool("zip_extract", "Extract a .zip into a folder.",
         params(["zip_path"], zip_path=s("the .zip"), destination=s("folder (default: next to the zip)")),
         zip_extract),
]
