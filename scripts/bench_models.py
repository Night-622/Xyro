"""Measure one model with one set of settings, the way the Xyro site runs it.

    .venv\\Scripts\\python scripts\\bench_models.py xyro-mini --placement fit --ubatch 2048 --threads 8

Starts llama-server with ModelManager's real arguments (plus the overrides), times the load,
then sends the real Xyro instructions and tools with "Write about 150 words about Roblox."
with prompt caching off. Prints one Markdown table row. Stop the site first: only one model
fits on the GPU.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from xyro import config  # noqa: E402
from xyro.models import ModelManager  # noqa: E402
from xyro.prompt import stable_prompt  # noqa: E402
from xyro.tools import tools_for  # noqa: E402


XYRO_SERVER = Path(__file__).resolve().parent.parent / "engine" / "build" / "xyro" / "bin" / "Release" / "xyro-server.exe"


async def bench(model_id: str, placement: str | None, ubatch: int | None, threads: int | None, port: int,
                exe: str = "llama", extra: list[str] | None = None, max_tokens: int = 220,
                file: str | None = None, mtp: bool | None = None) -> str:
    cfg = config.load()
    spec = cfg.models[model_id]
    over = {k: v for k, v in (("placement", placement), ("ubatch", ubatch), ("threads", threads),
                              ("file", Path(file) if file else None), ("mtp", mtp)) if v is not None}
    spec = cfg.models[model_id] = dataclasses.replace(spec, **over)
    cfg.backend_port = port
    mgr = ModelManager(cfg)
    mgr.log_path = cfg.workspace / ".xyro" / "bench-server.log"
    plain_args = mgr.args_for

    def args_for(s):                     # optionally Xyro's engine, with extra arguments
        a = plain_args(s)
        if exe == "xyro":
            a[0] = str(XYRO_SERVER)
        return a + (extra or [])
    mgr.args_for = args_for
    t0 = time.monotonic()
    await mgr.ensure(model_id)
    load_s = time.monotonic() - t0
    try:
        body = {
            "messages": [{"role": "system", "content": stable_prompt(cfg, model_id, False)},
                         {"role": "user", "content": "Write about 150 words about Roblox."}],
            "tools": [t.schema() for t in tools_for(spec.media, False)],
            "reasoning_effort": "none", "cache_prompt": False, "max_tokens": max_tokens, "temperature": 0.6,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
            r = await client.post(f"{mgr.base_url}/v1/chat/completions", json=body)
        r.raise_for_status()
        t = r.json()["timings"]
    finally:
        await mgr.shutdown()
    label = spec.display + (" (Xyro engine)" if exe == "xyro" else "") + (" MTP" if spec.mtp else "")
    return (f"| {label} | {spec.placement}{' ' + ' '.join(extra) if extra else ''} | {spec.ubatch or 'default'} | {spec.threads} | "
            f"{load_s:.0f} s | {t['prompt_per_second']:.0f} tok/s ({t['prompt_n']} tokens) | "
            f"{t['predicted_per_second']:.1f} tok/s |")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("model")
    p.add_argument("--placement", choices=["experts-in-ram", "fit"])
    p.add_argument("--ubatch", type=int)
    p.add_argument("--threads", type=int)
    p.add_argument("--port", type=int, default=8802)
    p.add_argument("--exe", choices=["llama", "xyro"], default="llama")
    p.add_argument("--extra", default="", help="extra server arguments, e.g. \"-ngl 0 -ot exps=CPU\"")
    p.add_argument("--max-tokens", type=int, default=220)
    p.add_argument("--file", help="another model file for the same model")
    p.add_argument("--mtp", choices=["on", "off"])
    a = p.parse_args()
    print(asyncio.run(bench(a.model, a.placement, a.ubatch, a.threads, a.port, a.exe,
                            a.extra.split() if a.extra else None, a.max_tokens, a.file,
                            None if a.mtp is None else a.mtp == "on")), flush=True)


if __name__ == "__main__":
    main()
