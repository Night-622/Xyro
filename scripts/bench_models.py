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
                file: str | None = None, mtp: bool | None = None, short: bool = False,
                temperature: float = 0.6, ctx: int | None = None, kv: str | None = None) -> str:
    cfg = config.load()
    spec = cfg.models[model_id]
    over = {k: v for k, v in (("placement", placement), ("ubatch", ubatch), ("threads", threads),
                              ("file", Path(file) if file else None), ("mtp", mtp), ("ctx", ctx),
                              ("kv_type", kv)) if v is not None}
    if exe == "plain":                   # plain llama-server, none of Xyro's engine settings
        over.update(engine="llama", engine_args=[])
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
        system = "You are a helpful assistant." if short else stable_prompt(cfg, model_id, False)
        body = {
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": "Write about 150 words about Roblox."}],
            **({} if short else {"tools": [t.schema() for t in tools_for(spec.media, False)]}),
            "reasoning_effort": "none", "cache_prompt": False, "max_tokens": max_tokens, "temperature": temperature, "seed": 1,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
            r = await client.post(f"{mgr.base_url}/v1/chat/completions", json=body)
        r.raise_for_status()
        t = r.json()["timings"]
        if short:                        # show the answer too, to judge quality alongside speed
            print((r.json()["choices"][0]["message"].get("content") or "").strip()[:700], flush=True)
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
    p.add_argument("--exe", choices=["llama", "xyro", "plain"], default="llama",
                   help="llama: as configured; xyro: force xyro-server; plain: llama-server without engine settings")
    p.add_argument("--extra", default="", help="extra server arguments, e.g. \"-ngl 0 -ot exps=CPU\"")
    p.add_argument("--max-tokens", type=int, default=220)
    p.add_argument("--file", help="another model file for the same model")
    p.add_argument("--mtp", choices=["on", "off"])
    p.add_argument("--temp", type=float, default=0.6, help="0 = always the same answer (for comparisons)")
    p.add_argument("--ctx", type=int, help="context size to try")
    p.add_argument("--kv", help="KV cache type to try, e.g. q8_0 (empty string = f16)")
    p.add_argument("--short", action="store_true",
                   help="a one-line prompt and no tools: measures writing speed without minutes of prompt reading")
    a = p.parse_args()
    print(asyncio.run(bench(a.model, a.placement, a.ubatch, a.threads, a.port, a.exe,
                            a.extra.split() if a.extra else None, a.max_tokens, a.file,
                            None if a.mtp is None else a.mtp == "on", a.short, a.temp, a.ctx, a.kv)), flush=True)


if __name__ == "__main__":
    main()
