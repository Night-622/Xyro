"""Starts, switches and stops the model server behind the Xyro site.

Only one chat model is in memory at a time: RAM (32 GB) and VRAM (8 GB) are too
small for two. Until Xyro Engine's own tier planner lands (design.md phases 2-3),
this drives llama-server from the pinned llama.cpp build, with placement chosen
per model kind:

  moe          experts in RAM, everything else on the GPU (-ot exps=CPU)
  dense        llama.cpp --fit decides how many layers fit on the GPU
  moe-streamed like moe, but weights stay memory-mapped so cold experts are
               read from disk on demand (NVMe for Max, HDD for Ultra)
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

import httpx

from .config import CUDA_BIN, LLAMA_BIN, Config, ModelSpec
from .progress import parse_load_event


class ModelError(RuntimeError):
    pass


class ModelManager:
    def __init__(self, cfg: Config, load_timeout: float | None = None):
        self.cfg = cfg
        self.load_timeout = load_timeout  # None: 10 min, or 60 min for streamed models
        self.proc: subprocess.Popen | None = None
        self.current: str | None = None
        self.state = "stopped"  # stopped | loading | ready | paused | error
        self.error = ""
        self.log_path = cfg.workspace / ".xyro" / "model-server.log"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()
        self._load = {"stage": "", "fraction": 0.0, "started": 0.0}

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.cfg.backend_port}"

    @property
    def progress(self) -> dict:
        """How far the current load has got, from llama-server's own progress reports."""
        started = self._load["started"]
        return {"model": self.current, "state": self.state, "stage": self._load["stage"],
                "fraction": self._load["fraction"],
                "elapsed": round(time.monotonic() - started, 1) if started else 0.0}

    def status(self) -> dict:
        return {"current": self.current, "state": self.state, "error": self.error}

    def args_for(self, spec: ModelSpec) -> list[str]:
        model_file = spec.main_file()
        if model_file is None:
            raise ModelError(f"{spec.display} isn't downloaded yet ({spec.file}).")
        a = [
            str(LLAMA_BIN / "llama-server.exe"),
            "-m", str(model_file),
            "--host", "127.0.0.1", "--port", str(self.cfg.backend_port),
            "-c", str(min(spec.ctx, 8192) if spec.kind == "moe-streamed" else spec.ctx),
            "-fa", "on",
            "--jinja",
            "-t", "8",                  # the 8 P-cores; E-cores slow token generation down
            "--no-webui",
            "--fit-target", "900",      # leave ~0.9 GB VRAM for Windows and the display
        ]
        # --fit only runs when neither -ngl nor -ot is given; it then moves the experts
        # to RAM itself and fills the GPU with as many dense layers as fit.
        if spec.kind in ("moe", "moe-streamed") and spec.placement != "fit":
            a += ["-ngl", "all", "-ot", "exps=CPU"]
        if spec.kind == "moe-streamed":
            # Each prompt batch streams the experts from disk once: bigger batches, fewer passes.
            a += ["-b", "2048", "-ub", "2048"]
        if spec.vision and spec.vision.is_file():
            a += ["--mmproj", str(spec.vision)]
        else:
            a += ["--no-mmproj"]
        return a

    async def ensure(self, model_id: str) -> None:
        """Make sure `model_id` is loaded and answering. Switches models if needed."""
        async with self._lock:
            if self.current == model_id and self.state == "ready" and self._alive():
                return
            spec = self.cfg.models.get(model_id)
            if spec is None:
                raise ModelError(f"Unknown model {model_id!r}.")
            if not spec.available():
                raise ModelError(f"{spec.display} isn't fully downloaded yet.")
            await self._stop()
            await self._start(spec)

    async def pause(self) -> str | None:
        """Free the GPU for image/video/3D work. Returns the model to resume."""
        async with self._lock:
            was = self.current if self.state == "ready" else None
            await self._stop()
            if was:
                self.state, self.current = "paused", was
            return was

    async def resume(self, model_id: str | None) -> None:
        if model_id:
            await self.ensure(model_id)

    async def shutdown(self) -> None:
        async with self._lock:
            await self._stop()

    # --- internals -------------------------------------------------------
    def _alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    async def _start(self, spec: ModelSpec) -> None:
        env = dict(os.environ)
        env["PATH"] = f"{CUDA_BIN};{LLAMA_BIN};{env.get('PATH', '')}"
        log = open(self.log_path, "w", encoding="utf-8", errors="replace")
        self.state, self.current, self.error = "loading", spec.id, ""
        self._load = {"stage": "starting", "fraction": 0.0, "started": time.monotonic()}
        self.proc = subprocess.Popen(
            self.args_for(spec), stdout=log, stderr=subprocess.STDOUT, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        # Big streamed models can take many minutes to map and warm up.
        timeout = self.load_timeout or (3600 if spec.kind == "moe-streamed" else 600)
        deadline = time.monotonic() + timeout
        watcher = asyncio.create_task(self._watch_load())
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                while time.monotonic() < deadline:
                    if not self._alive():
                        self.state = "error"
                        self.error = self._tail_log()
                        raise ModelError(f"{spec.display} failed to start:\n{self.error}")
                    try:
                        r = await client.get(f"{self.base_url}/health")
                        if r.status_code == 200:
                            self.state = "ready"
                            self._load.update(stage="ready", fraction=1.0)
                            return
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(1)
            self.state, self.error = "error", "timed out while loading"
            raise ModelError(f"{spec.display} took too long to load.")
        finally:
            watcher.cancel()

    async def _watch_load(self) -> None:
        """Follow llama-server's /models/sse load progress until the model is loaded."""
        while True:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=2)) as client:
                    async with client.stream("GET", f"{self.base_url}/models/sse") as r:
                        async for line in r.aiter_lines():
                            ev = parse_load_event(line)
                            if ev and ev.get("loaded"):
                                return
                            if ev:
                                self._load.update(stage=ev["stage"], fraction=ev["fraction"])
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)  # not listening yet, or the stream closed

    async def _stop(self) -> None:
        if self._alive():
            self.proc.terminate()
            for _ in range(50):
                if self.proc.poll() is not None:
                    break
                await asyncio.sleep(0.2)
            else:
                self.proc.kill()
        self.proc, self.current, self.state = None, None, "stopped"

    def _tail_log(self, n: int = 15) -> str:
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(lines[-n:])
        except OSError:
            return ""
