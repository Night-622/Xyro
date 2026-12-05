"""Can each Xyro model turn a picture into a proper 3D model on its own? Runs real chats on the site.

  python scripts/blender_eval.py --models xyro-nano xyro --tasks trophy stool [--minutes 25]

For each model x task: copies the reference pictures (tests/fixtures/blender) into Xyro Files, asks the
model to build the object in Blender and work until each view matches, approves anything it asks
(as the owner would for this test), then scores the saved .blend itself with blender_compare.
Results: Xyro Files/blender-eval/results.json (+ a line per run printed as it goes).
"""
import argparse
import asyncio
import json
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from xyro.config import Config  # noqa: E402
from xyro.tools.base import ToolContext  # noqa: E402
from xyro.tools.blender import blender, blender_compare  # noqa: E402

BASE = "http://127.0.0.1:8800"
FIX = ROOT / "tests" / "fixtures" / "blender"
TASKS = {
    "trophy": ("a gold trophy cup on a dark base", 0.30, ["front"]),
    "stool": ("a wooden bar stool", 0.65, ["front", "right"]),
    "cone": ("a traffic cone", 0.70, ["front"]),
    "stopsign": ("a stop sign on a pole", 2.40, ["front", "right"]),
}


def token() -> str:
    html = httpx.get(BASE + "/").text
    return re.search(r'TOKEN = "([^"]+)"', html)[1]


def run_chat(tok, model, task, ws, minutes):
    what, height, views = TASKS[task]
    pics = []
    for v in views:
        dst = ws / "blender-eval" / f"{task}-{v}.png"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(FIX / f"{task}-{v}.png", dst)
        pics.append((v, dst))
    blend = f"3d/eval/{model}-{task}.blend"
    for old in (ws / blend, ws / (blend + "1")):          # never score a file left from an earlier run
        old.unlink(missing_ok=True)
    pic_list = "; ".join(f"blender-eval/{p.name} ({v} view)" for v, p in pics)
    msg = (f"Build this object as a proper 3D model in Blender, from the reference picture(s): {pic_list}. "
           f"It is {what}, about {height} m tall. Save it as {blend}. Work on your own until it is right: "
           f"compare with every picture and keep improving until each view matches 90% or better and the model "
           f"is made of proper separate coloured parts. Then reply with the final scores.")
    H = {"x-xyro-token": tok}
    sid = "bev" + uuid.uuid4().hex[:9]
    stats = {"model": model, "task": task, "tools": 0, "blender_runs": 0, "compares": 0, "errors": 0,
             "scores_seen": [], "approvals": 0, "questions": 0}
    t0 = time.time()
    deadline = t0 + minutes * 60
    reply = ""
    with httpx.Client(timeout=None) as c:
        with c.stream("POST", BASE + "/api/chat", headers=H, json={
                "session_id": sid, "message": msg, "model": model, "effort": "medium", "plan_mode": False,
                "attachments": [str(p) for _, p in pics]}) as r:
            for line in r.iter_lines():
                if time.time() > deadline:
                    c.post(f"{BASE}/api/stop/{sid}", headers=H)
                    stats["timed_out"] = True
                    deadline = float("inf")
                if not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:])
                t = ev.get("type")
                if t == "approval":
                    stats["approvals"] += 1
                    c.post(f"{BASE}/api/approval/{ev['id']}", headers=H, json={"approved": True})
                elif t == "question":
                    stats["questions"] += 1
                    opts = ev.get("options") or []
                    c.post(f"{BASE}/api/answer/{ev['id']}", headers=H, json={
                        "answers": [opts[0]["label"] if opts and isinstance(opts[0], dict) else (opts[:1] or [""])[0]],
                        "other": "Your choice, go ahead on your own."})
                elif t == "tool_start":
                    stats["tools"] += 1
                    stats["blender_runs"] += ev.get("name") == "blender"
                    stats["compares"] += ev.get("name") == "blender_compare"
                elif t == "tool_end":
                    stats["errors"] += not ev.get("ok", True)
                    m = re.search(r"from the (\w+): (\d+)%", ev.get("text", ""))
                    if m:
                        stats["scores_seen"].append(f"{m[1]} {m[2]}")
                elif t == "text":
                    reply += ev.get("text", "")
                elif t == "error":
                    stats.setdefault("site_errors", []).append(str(ev.get("text", ""))[:400])
    stats["minutes"] = round((time.time() - t0) / 60, 1)
    stats["reply"] = reply.strip()[-600:]
    stats["session"] = sid
    return stats, blend, pics


async def _yes(*a, **k):
    return True


async def _quiet(ev):
    pass


def score(ws, blend, pics, stats):
    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=_yes, emit=_quiet)
    path = ws / blend
    if not path.is_file():
        stats["final"] = {"error": "no .blend saved"}
        return
    final = {}
    for v, p in pics:
        r = asyncio.run(blender_compare(ctx, str(p), file=str(path), view=v))
        m = re.search(r": (\d+)%", r.text)
        final[v] = int(m[1]) if m else r.text[:120]
        stats.setdefault("compare_pictures", []).extend(r.images)
    r = asyncio.run(blender(ctx, "pass", file=str(path)))        # just the preview of what it saved
    stats["parts"] = r.text.splitlines()[2] if len(r.text.splitlines()) > 2 else ""
    stats["preview"] = r.images[0] if r.images else ""
    stats["final"] = final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["xyro-nano", "xyro"])
    ap.add_argument("--tasks", nargs="+", default=list(TASKS))
    ap.add_argument("--minutes", type=float, default=25)
    a = ap.parse_args()
    ws = Config().workspace
    out = ws / "blender-eval" / "results.json"
    results = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else []
    for model in a.models:
        for task in a.tasks:
            stats, blend, pics = run_chat(token(), model, task, ws, a.minutes)
            score(ws, blend, pics, stats)
            results.append(stats)
            out.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print(f"{model:10} {task:9} final={stats['final']} seen={stats['scores_seen'][-4:]} "
                  f"blender={stats['blender_runs']} compare={stats['compares']} errors={stats['errors']} "
                  f"{stats['minutes']} min {'TIMEOUT' if stats.get('timed_out') else ''}", flush=True)


if __name__ == "__main__":
    main()
