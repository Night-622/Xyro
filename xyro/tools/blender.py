"""Blender: build 3D models with Python scripts (headless Blender + Xyro's `xb` helper kit), look at them
from four sides after every run, and score them against a reference picture.

A script that only uses Blender, the kit and plain maths runs straight away (files can only be saved
inside Xyro Files or the project folder). Anything else (opening files, other modules, system calls)
asks the owner first, like run_command.
"""
from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ..config import ROOT
from ..progress import kill_tree, wait_or_stop
from .base import Tool, ToolContext, ToolResult, b, params, s

XB_DIR = ROOT / "xyro" / "blender"
SAFE_MODULES = {"bpy", "bmesh", "mathutils", "math", "random", "xb", "numpy", "itertools", "functools",
                "collections", "colorsys", "statistics"}
BANNED_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr",
                "setattr", "delattr", "input", "breakpoint", "exit", "quit", "help", "memoryview"}
BANNED_ATTRS = {"save", "save_render", "save_as_mainfile", "save_mainfile", "filepath", "filepath_raw",
                "write", "handlers", "texts", "utils", "app", "script", "preferences", "extensions",
                "export_scene", "export_mesh", "import_scene", "import_mesh", "wm", "image", "system",
                "addon_utils", "libraries", "file", "sequencer", "render"}
TIMEOUT = 240


def find_blender() -> Path | None:
    """The newest Blender in Program Files (or BLENDER_EXE)."""
    env = os.environ.get("BLENDER_EXE")
    if env and Path(env).is_file():
        return Path(env)
    base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
    found = sorted(base.glob("Blender */blender.exe"),
                   key=lambda p: [int(x) for x in re.findall(r"\d+", p.parent.name)] or [0])
    return found[-1] if found else None


def script_worries(code: str) -> list[str]:
    """Why a script needs the owner's OK (empty = it only builds a model). Not a sandbox: it keeps an
    honest model on the safe path, and anything unusual goes to the owner instead of being refused."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"syntax error on line {e.lineno}: {e.msg}"]
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [f"imports {a.name}" for a in node.names if a.name.split(".")[0] not in SAFE_MODULES]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in SAFE_MODULES or node.level:
                out.append(f"imports from {node.module}")
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            out.append(f"uses {node.id}()")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                out.append(f"touches .{node.attr}")
            elif node.attr in BANNED_ATTRS and not (isinstance(node.value, ast.Name) and node.value.id == "xb"):
                # bpy.ops.render / scene.render settings are fine to READ, but a script needs none of it
                out.append(f"uses .{node.attr}")
    return sorted(set(out))


def _blend_path(ctx: ToolContext, file: str) -> Path:
    """The .blend to use: the one given, else the one this chat last built, else 3d/model.blend."""
    last = ctx.session.get("blender_file") if isinstance(ctx.session, dict) else None
    name = file or last or "3d/model.blend"
    if not name.lower().endswith(".blend"):
        name += ".blend"
    p = ctx.resolve(name)
    return p


def _roots(ctx: ToolContext) -> list[str]:
    roots = [str(ctx.workspace)]
    proj = ctx.session.get("project") if isinstance(ctx.session, dict) else None
    if proj:
        roots.append(str(proj))
    return roots


RUNNER = r'''
import sys, json, traceback
sys.path.insert(0, {xb_dir!r})
import bpy
import xb
job = json.loads({job!r})
xb._setup(job["roots"], job["workspace"])
if not job["existing"]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
ok = True
if job.get("code") is not None:
    g = {{"__name__": "__xyro_script__", "xb": xb}}      # xb.box(...) works too
    exec("from xb import *", g)
    exec("from math import sin, cos, tan, atan2, pi, sqrt, radians, degrees", g)
    try:
        exec(compile(job["code"], "<your script>", "exec"), g)
    except Exception as e:
        ok = False
        lines = job["code"].splitlines()
        where = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "<your script>"]
        msg = f"{{type(e).__name__}}: {{e}}"
        if where:
            n = where[-1].lineno
            msg = f"Line {{n}}: {{lines[n - 1].strip() if 0 < n <= len(lines) else ''}}\n" + msg
        inner = [f for f in traceback.extract_tb(e.__traceback__) if f.filename.endswith("xb.py")]
        if inner:
            msg += f"\n(inside xb.{{inner[-1].name}})"
        print("@@ERR@@" + json.dumps(msg))
out = {{"ok": ok}}
if ok:
    if job.get("save"):
        bpy.data.objects.get("_xb_cam") and bpy.data.objects.remove(bpy.data.objects["_xb_cam"], do_unlink=True)
        xb.save(job["blend"])
    out["report"] = xb.report()
    if job.get("preview"):
        out["preview"] = xb._preview(job["preview"], job.get("views") or ("front", "right", "top", "persp"))
    out["compares"] = []
    for c in job.get("compares") or []:
        try:
            out["compares"].append(xb._compare(c["reference"], c["view"], c["out"]))
        except Exception as e:
            tb = traceback.extract_tb(e.__traceback__)[-1]
            out["compares"].append({{"error": f"{{type(e).__name__}}: {{e}} (xb.{{tb.name}} line {{tb.lineno}})"}})
print("\n@@XB@@" + json.dumps(out))
'''


async def _run_blender(ctx: ToolContext, job: dict, blend: Path, label: str) -> tuple[dict, str, str]:
    exe = find_blender()
    if exe is None:
        return {}, "", "Blender isn't installed (looked in Program Files\\Blender Foundation)."
    tmp = Path(tempfile.gettempdir()) / f"xyro-blender-{os.getpid()}-{time.monotonic_ns()}.py"
    tmp.write_text(RUNNER.format(xb_dir=str(XB_DIR), job=json.dumps(job)), encoding="utf-8")
    args = [str(exe), "-b"]
    if job["existing"]:
        args.append(str(blend))
    else:
        args.append("--factory-startup")
    args += ["--python-exit-code", "1", "--python", str(tmp)]
    await ctx.emit({"type": "progress", "text": f"Blender: {label}..."})
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, cwd=str(ctx.workspace), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW)
        task = asyncio.ensure_future(proc.communicate())
        how = await wait_or_stop(asyncio.shield(task), ctx.stop_event, TIMEOUT)
        if how != "done":
            kill_tree(proc.pid)
            task.cancel()
            if how == "stopped":
                return {}, "", "Stopped."
            return {}, "", f"Blender took longer than {TIMEOUT} s and was stopped. Make the script simpler " \
                           f"(fewer parts, lower segment counts, fewer booleans)."
        text = task.result()[0].decode("utf-8", "replace")
    finally:
        tmp.unlink(missing_ok=True)
    result, err, printed = {}, "", []
    for line in text.splitlines():
        if line.startswith("@@XB@@"):
            result = json.loads(line[6:])
        elif line.startswith("@@ERR@@"):
            err = json.loads(line[7:])
        elif not _noise(line):
            printed.append(line)
    if not result and not err:
        tail = "\n".join(text.splitlines()[-25:])
        err = f"Blender stopped without finishing:\n{tail}"
    return result, "\n".join(printed[-40:]).strip(), err


_NOISE = re.compile(r"^(Blender \d|Read prefs|Read blend|Fra:|Saved \"|Info:|Warning: .*(color management|"
                    r"Unable to)|Blender quit|$|found bundled python|Time: |Writing: |Saving: |"
                    r"Read new prefs|.*SDL|Color management|register_class|.*OpenColorIO)")


_LOG = re.compile(r"^\d\d:\d\d\.\d+\s+\S+\s+\|")      # Blender 5's own log lines ("00:02.625  render | Saved: ...")


def _noise(line: str) -> bool:
    return bool(_NOISE.match(line.strip()) or _LOG.match(line.strip()))


def _as_list(value) -> list:
    """Models sometimes send a list as text ("['a', 'b']"): accept it."""
    if isinstance(value, str):
        t = value.strip()
        if t.startswith("["):
            try:
                import ast
                got = ast.literal_eval(t)
                return [str(v) for v in got] if isinstance(got, (list, tuple)) else [t]
            except (ValueError, SyntaxError):
                t = t.strip("[]")
        return [c.strip().strip("\"'") for c in re.split(r"[;\n]|,(?=\s*['\"])", t) if c.strip()]
    return list(value or [])


QUICK_CARD = """xb QUICK CARD (already loaded: no imports, and don't use bpy.ops / bpy.data directly):
- From a picture (best start): reset(); from_picture("model", "pic.png", height=H, side="pic-right.png")
- Shapes: box(name, size=(x,y,z), at=(x,y,z), bevel=0.01, color="#hex") | cylinder(name, r, h, at, rot=(90,0,0))
  sphere(name, r, at, scale=(1,1,1)) | cone(name, r1, r2, h, at) | torus(name, R, r, at, rot)
  lathe(name, [(radius, z), ...]) | extrude(name, [(u, v), ...], depth) | tube(name, [(x,y,z), ...], r)
- Placing: stack(["base", "body", "top"]) | on_top(part, below) | fit(height=H) | ground()
- Fixing: make_round(part) | make_square(part) | delete(part) | color(part, "#hex") | cut(a, b)
- Full guide and examples: load_skill("blender")."""


def _parse_refs(ctx: ToolContext, compare) -> tuple[list[tuple[Path, str]], str]:
    """["pics/cup.png front", ...] -> [(path, view)]; an error message instead when something is off."""
    compare = _as_list(compare)
    out = []
    for item in compare or []:
        item = str(item).strip()
        m = re.match(r"^(.*?)[\s:,]+(front|back|right|left|top)$", item, re.I)
        path, view = (m[1].strip(), m[2].lower()) if m else (item, "front")
        ref = ctx.resolve(path.strip("\"'"))
        ctx.check_read(ref)
        if not ref.is_file():
            return [], f"No picture at {ref} (compare items look like \"pics/cup-front.png front\")."
        out.append((ref, view))
    return out, ""


def _compare_text(c: dict, ref_name: str, view: str) -> str:
    if c.get("error"):
        return f"Compare with {ref_name} ({view}) failed: {c['error']}"
    score = c["score"]
    verdict = ("Excellent match." if score >= 0.9 else "Close: fix the notes below and compare again." if score >= 0.8
               else "Not there yet: fix the biggest problems below first, then compare again.")
    lines = [f"Match with {ref_name} from the {view}: {round(score * 100)}% (outline overlap). {verdict}"]
    lines += [f"- {n}" for n in c.get("notes", [])[:10]] or ["- No big differences found."]
    lines.append("Widths at each height (fraction of the height), picture vs yours: " + ", ".join(
        f"{w['height_pct']}%: {w['picture']} vs {w['yours']}" for w in c.get("widths", [])))
    return "\n".join(lines)


COMPARE_TAIL = ("Compare picture(s) attached: REFERENCE | YOURS | DIFF (red = missing from yours, blue = extra in "
                "yours). One straight view can't see depth: also check the TOP and 3/4 tiles of your preview.")


async def blender(ctx: ToolContext, script: str = "", file: str = "", script_file: str = "",
                  preview: bool = True, views: list | str | None = None, compare: list | str | None = None
                  ) -> ToolResult:
    """Run a Blender Python script on a .blend file, save it, look at it from four sides, and (with compare=)
    score it against reference pictures."""
    if script_file and not script:
        sp = ctx.resolve(script_file)
        ctx.check_read(sp)
        if not sp.is_file():
            return ToolResult(f"No script at {sp}. Write it first with write_file.", is_error=True)
        script = sp.read_text(encoding="utf-8")
    if not script.strip():
        return ToolResult("Give script (Python using the xb kit) or script_file.", is_error=True)
    blend = _blend_path(ctx, file)
    if not await ctx.allow_write(blend, "Save a Blender file"):
        return ToolResult("The user declined.", is_error=True)
    worries = script_worries(script)
    if worries and not (len(worries) == 1 and worries[0].startswith("syntax error")):
        if not await ctx.approve("Run a Blender script that does more than build a model",
                                 "It " + "; ".join(worries) + f"\n\n{script[:3000]}", "command", blend.parent):
            return ToolResult("Not run: the owner declined. Build models with the xb kit only (no open(), "
                              "no other imports, save/export with save()/export()).", is_error=True)
    elif worries:
        return ToolResult(f"Not run: {worries[0]}. Fix it and run again.", is_error=True)
    remembered = ctx.session.setdefault("blender_refs", {}) if isinstance(ctx.session, dict) else {}
    if compare:
        refs, problem = _parse_refs(ctx, compare)
        if problem:
            return ToolResult(problem, is_error=True)
        remembered[str(blend)] = [[str(r), v] for r, v in refs]
    refs = [(Path(r), v) for r, v in remembered.get(str(blend), [])]
    blend.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%H%M%S')
    shot = ctx.workspace / "3d" / "previews" / f"{blend.stem}-{stamp}.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    job = {"code": script, "existing": blend.is_file(), "blend": str(blend), "save": True,
           "preview": str(shot) if preview else None, "roots": _roots(ctx), "workspace": str(ctx.workspace),
           "views": _views(views),
           "compares": [{"reference": str(r), "view": v,
                         "out": str(shot.parent / f"{blend.stem}-vs-{v}-{stamp}.png")} for r, v in refs]}
    result, printed, err = await _run_blender(ctx, job, blend, "running your script")
    first = isinstance(ctx.session, dict) and not ctx.session.get("blender_card")
    raw_bpy = bool(re.search(r"\bbpy\.(ops|data)\b", script))
    if isinstance(ctx.session, dict):
        ctx.session["blender_card"] = True
    if err:
        more = f"\nPrinted:\n{printed}" if printed else ""
        card = "\n\n" + QUICK_CARD if (first or raw_bpy) else ""
        return ToolResult(f"The script failed, nothing was saved (the last good version of {blend.name} is "
                          f"unchanged).\n{err}{more}\nFix that line and run again.{card}", is_error=True)
    if isinstance(ctx.session, dict):
        ctx.session["blender_file"] = str(blend)      # later calls without file= keep building this one
    parts = [f"Saved {blend}", result.get("report", "")]
    if first or raw_bpy:
        parts.append(QUICK_CARD)
    if printed:
        parts.append("Printed:\n" + printed)
    images = []
    if result.get("preview") and Path(result["preview"]).is_file():
        images = [result["preview"]]
        shown = _views(views) or ["front", "right", "top", "persp"]
        names = [{"persp": "3/4"}.get(v, v.upper()) for v in shown] + ["3/4"] * (4 - len(shown))
        parts.append(f"Preview attached: {names[0]} (top-left), {names[1]} (top-right), {names[2]} (bottom-left), "
                     f"{names[3]} (bottom-right). LOOK at it now: list what is wrong or missing compared with what "
                     "you want (proportions, parts, positions, colours), then fix it before moving on.")
    scores = []
    for (r, v), c, job_c in zip(refs, result.get("compares") or [], job["compares"]):
        parts.append(_compare_text(c, r.name, v))
        if not c.get("error"):
            scores.append(c["score"])
            if Path(job_c["out"]).is_file():
                images.append(job_c["out"])
    if scores:
        parts.append(COMPARE_TAIL)
        best = _keep_best(ctx, blend, script, min(scores))
        if best:
            parts.append(best)
        stuck = _stuck_note(ctx, blend, refs, result.get("compares") or [], min(scores))
        if stuck:
            parts.append(stuck)
        if min(scores) >= 0.9:
            parts.append("Every view is at 90% or more. Check colours and separate parts against the picture; "
                         "if they are right too, you're done.")
    return ToolResult("\n\n".join(p for p in parts if p), files=[str(blend)], images=images)


def _keep_best(ctx: ToolContext, blend: Path, script: str, score: float) -> str:
    """Remember the best-scoring script for this model; say so when a run makes things clearly worse."""
    if not isinstance(ctx.session, dict):
        return ""
    best = ctx.session.setdefault("blender_best", {}).get(str(blend))
    keep = blend.with_name(f"{blend.stem}-best.py")
    try:
        shown = keep.resolve().relative_to(ctx.workspace.resolve()).as_posix()
    except ValueError:
        shown = str(keep)
    best_blend = blend.with_name(f"{blend.stem}-best.blend")
    if best is None or score > best:
        ctx.session["blender_best"][str(blend)] = score
        keep.write_text(script, encoding="utf-8")
        shutil.copyfile(blend, best_blend)
        return f"Best so far ({round(score * 100)}%): this script is kept as {shown}."
    if score < best - 0.05 and best >= 0.9 and best_blend.is_file():
        # A passing model must never be lost to a worse polish (slow models time out right after one).
        trial = blend.with_name(f"{blend.stem}-try.blend")
        shutil.copyfile(blend, trial)
        shutil.copyfile(best_blend, blend)
        return (f"WORSE: this run scored {round(score * 100)}%, your best was {round(best * 100)}%. {blend.name} "
                f"still holds the {round(best * 100)}% version (this try is kept as {trial.name}). The best was "
                f"already at 90%+: unless the preview shows a real mistake, you're done; reply with the scores.")
    if score < best - 0.05:
        return (f"WORSE: this run scored {round(score * 100)}%, your best was {round(best * 100)}% (its script is "
                f"kept as {shown}). Go back to it: blender(script_file=\"{shown}\"), then change ONE thing at a "
                "time (make_round(part), make_square(part), or one part's numbers) and keep a change only if the "
                "score holds.")
    return ""


def _stuck_note(ctx: ToolContext, blend: Path, refs, compares, score: float) -> str:
    """Small models nudge numbers forever. After 3 runs without real progress, name the better method
    with a ready line of code."""
    if not isinstance(ctx.session, dict):
        return ""
    hist = ctx.session.setdefault("blender_scores", {}).setdefault(str(blend), [])
    hist.append(score)
    far_off = len(hist) == 1 and score < 0.8       # slow models can't afford 4 runs to hear this
    if not far_off:
        if score >= 0.9 or len(hist) < 4 or max(hist[-3:]) > max(hist[:-3]) + 0.02:
            return ""
        if len(hist) % 3 != 1:                     # say it on the 4th, 7th, 10th... stuck run, not every run
            return ""
    (ref, view), c = refs[0], compares[0]
    try:
        rel = ref.resolve().relative_to(ctx.workspace.resolve()).as_posix()   # how a script names it
    except ValueError:
        rel = str(ref).replace("\\", "/")
    h = (c.get("model_size") or [0, 0, 1])[2] or 1.0
    side = next((r for r, v in refs if v in ("right", "left") and r != ref), None)
    side_arg = ""
    if side is not None:
        try:
            side_arg = f', side="{side.resolve().relative_to(ctx.workspace.resolve()).as_posix()}"'
        except ValueError:
            side_arg = f', side="{str(side).replace(chr(92), "/")}"'
    code = f"    reset()\n    from_picture(\"model\", \"{rel}\", height={h:.3f}{side_arg})\n"
    if far_off:
        head = (f"FAR OFF: {round(score * 100)}% on the first try (90% passes). Don't measure pixels or nudge numbers: the "
                "fastest way to 90% is method A. Replace your whole script with these two lines and run it. "
                "They build the model straight from the picture, in coloured parts:")
    else:
        head = (f"STUCK: {len(hist)} runs, best {round(max(hist) * 100)}%, and the last 3 didn't beat it. Stop "
                "nudging numbers. Switch method NOW (method A in the skill): replace your whole script with these "
                "two lines and run it. They build the model straight from the picture, in coloured parts:")
    tail = ("  Then fix only what is still wrong; don't add parts the picture already shows."
            + ("" if side_arg else "\n- Open frames you can see through (chair, stool, ladder) need a side "
               "picture for this; without one, build real parts and fix what the DIFF shows in red and blue."))
    return "\n".join([head, code + tail])


def _views(views) -> list[str] | None:
    if not views:
        return None
    if isinstance(views, str):
        views = [v.strip(" '\"[]") for v in views.replace(",", " ").split()]
    ok = [v.lower() for v in views if v.lower() in ("front", "back", "right", "left", "top", "persp")]
    return ok[:4] or None


async def blender_compare(ctx: ToolContext, reference: str, file: str = "", view: str = "front") -> ToolResult:
    """Score the model against a reference picture from the same side."""
    view = (view or "front").lower()
    if view not in ("front", "back", "right", "left", "top"):
        return ToolResult("view must be front, back, right, left or top.", is_error=True)
    ref = ctx.resolve(reference)
    ctx.check_read(ref)
    if not ref.is_file():
        return ToolResult(f"No picture at {ref}.", is_error=True)
    blend = _blend_path(ctx, file)
    if not blend.is_file():
        return ToolResult(f"No model at {blend}. Build it first with the blender tool.", is_error=True)
    out = ctx.workspace / "3d" / "previews" / f"{blend.stem}-vs-{view}-{time.strftime('%H%M%S')}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    job = {"code": None, "existing": True, "blend": str(blend), "save": False, "preview": None,
           "compares": [{"reference": str(ref), "view": view, "out": str(out)}],
           "roots": _roots(ctx), "workspace": str(ctx.workspace)}
    result, printed, err = await _run_blender(ctx, job, blend, f"comparing with {ref.name}")
    if err:
        return ToolResult(f"Compare failed: {err}", is_error=True)
    c = (result.get("compares") or [{}])[0]
    if c.get("error"):
        return ToolResult(c["error"], is_error=True)
    if isinstance(ctx.session, dict):                  # remember it, so the next blender run compares too
        refs = ctx.session.setdefault("blender_refs", {}).setdefault(str(blend), [])
        if [str(ref), view] not in refs:
            refs.append([str(ref), view])
    return ToolResult(_compare_text(c, ref.name, view) + "\n" + COMPARE_TAIL, files=[str(out)], images=[str(out)])


TOOLS = [
    Tool("blender",
         "Build or change a 3D model in Blender with a Python script (the xb kit is preloaded: box, cylinder, "
         "sphere, torus, lathe, extrude, tube, from_picture, outline, profile, stack, on_top, fit, bevel, smooth, mirror, array, "
         "cut, color, export...; load_skill('blender') first). Saves the .blend and sends back a 4-view preview. "
         "Working from a picture? Pass compare=[\"pic.png front\"] once: every run then also scores itself "
         "against it. Write each script as a full rebuild starting with reset().",
         params([], script=s("Python using the xb kit (start with reset())"),
                file=s("the .blend to build into (remembered for this chat; default 3d/model.blend)"),
                script_file=s("instead of script: a .py file to run (handy for long scripts you edit)"),
                compare={"type": "array", "items": {"type": "string"},
                         "description": "reference pictures as \"path view\", e.g. [\"pics/cup-front.png front\", "
                                        "\"pics/cup-right.png right\"]; remembered for this .blend, so later runs "
                                        "compare automatically"},
                preview=b("send back the 4-view picture (default true)"),
                views={"type": "array", "items": {"type": "string"},
                       "description": "up to 4 preview views: front, back, right, left, top, persp "
                                      "(default front, right, top, persp; use back to check the rear)"}),
         blender),
    Tool("blender_compare",
         "Compare a Blender model with a reference picture of the object from one side: a match score "
         "(0-100%), what is too wide/narrow/missing where, and a side-by-side picture. After this, every "
         "blender run on that file compares automatically.",
         params(["reference"], reference=s("picture of the object (plain background works best)"),
                file=s("the .blend (default: the one this chat last built)"),
                view=s("which side the picture shows: front (default), back, right, left or top")),
         blender_compare, read_only=True),
]
