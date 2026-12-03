"""Checks that xyro-server answers exactly like llama-server (temperature 0, fixed seed).

    .venv\\Scripts\\python scripts\\engine_parity.py xyro-mini

Runs three servers one after another on port 8803 (stop the site first: one model fits on the GPU):
  1. llama-server with the site's normal arguments
  2. xyro-server with the same arguments                      -> must match 1
  3. llama-server with -ot "attn=CPU" vs xyro-server with -ot "attn=XYRO_PINNED"   -> must match
Prints PASS/FAIL per pair; exit code 1 on any mismatch.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from xyro import config  # noqa: E402
from xyro.config import CUDA_BIN, LLAMA_BIN  # noqa: E402
from xyro.models import ModelManager  # noqa: E402

XYRO_BIN = ROOT / "engine" / "build" / "xyro" / "bin" / "Release"
PROMPT = "Write a Luau function that returns the sum of a table of numbers, then explain it in two sentences."
PORT = 8803


def run(exe: Path, args: list[str]) -> str:
    env = {**__import__("os").environ, "PATH": f"{CUDA_BIN};{exe.parent};" + __import__("os").environ["PATH"]}
    log = open(ROOT / "engine" / "build" / "parity-server.log", "w")
    p = subprocess.Popen([str(exe)] + args, stdout=log, stderr=subprocess.STDOUT, env=env,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(600):
            if p.poll() is not None:
                raise RuntimeError(f"{exe.name} exited, see engine/build/parity-server.log")
            try:
                if httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        r = httpx.post(f"http://127.0.0.1:{PORT}/completion", timeout=600, json={
            "prompt": PROMPT, "n_predict": 64, "temperature": 0, "seed": 1, "cache_prompt": False})
        return r.json()["content"]
    finally:
        p.kill()
        p.wait()
        log.close()


def main() -> int:
    model_id = sys.argv[1] if len(sys.argv) > 1 else "xyro-mini"
    cfg = config.load()
    cfg.backend_port = PORT
    base = ModelManager(cfg).args_for(cfg.models[model_id])[1:]      # drop the exe; keep the site's arguments
    if "--slot-save-path" in base:                                    # not needed for a one-off check
        i = base.index("--slot-save-path")
        del base[i:i + 2]
    llama, xyro = LLAMA_BIN / "llama-server.exe", XYRO_BIN / "xyro-server.exe"
    ok = True
    pairs = [("same arguments", (llama, base), (xyro, base)),
             ("attention in pinned RAM", (llama, base + ["-ot", "attn=CPU"]), (xyro, base + ["-ot", "attn=XYRO_PINNED"]))]
    for name, (e1, a1), (e2, a2) in pairs:
        t1, t2 = run(e1, a1), run(e2, a2)
        same = t1 == t2
        ok &= same
        print(f"{'PASS' if same else 'FAIL'}  {name}: {len(t1)} chars{'' if same else f' | llama: {t1[:80]!r} | xyro: {t2[:80]!r}'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
