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


async def bench(model_id: str, placement: str | None, ubatch: int | None, threads: int | None, port: int) -> str:
    cfg = config.load()
    spec = cfg.models[model_id]
    over = {k: v for k, v in (("placement", placement), ("ubatch", ubatch), ("threads", threads)) if v is not None}
    spec = cfg.models[model_id] = dataclasses.replace(spec, **over)
    cfg.backend_port = port
    mgr = ModelManager(cfg)
    mgr.log_path = cfg.workspace / ".xyro" / "bench-server.log"
    t0 = time.monotonic()
    await mgr.ensure(model_id)
    load_s = time.monotonic() - t0
    try:
        body = {
            "messages": [{"role": "system", "content": stable_prompt(cfg, model_id, False)},
                         {"role": "user", "content": "Write about 150 words about Roblox."}],
            "tools": [t.schema() for t in tools_for(spec.media, False)],
            "reasoning_effort": "none", "cache_prompt": False, "max_tokens": 220, "temperature": 0.6,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
            r = await client.post(f"{mgr.base_url}/v1/chat/completions", json=body)
        r.raise_for_status()
        t = r.json()["timings"]
    finally:
        await mgr.shutdown()
    return (f"| {spec.display} | {spec.placement} | {spec.ubatch or 'default'} | {spec.threads} | "
            f"{load_s:.0f} s | {t['prompt_per_second']:.0f} tok/s ({t['prompt_n']} tokens) | "
            f"{t['predicted_per_second']:.1f} tok/s |")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("model")
    p.add_argument("--placement", choices=["experts-in-ram", "fit"])
    p.add_argument("--ubatch", type=int)
    p.add_argument("--threads", type=int)
    p.add_argument("--port", type=int, default=8802)
    a = p.parse_args()
    print(asyncio.run(bench(a.model, a.placement, a.ubatch, a.threads, a.port)), flush=True)


if __name__ == "__main__":
    main()
