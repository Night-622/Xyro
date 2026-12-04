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
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import httpx

from .config import CUDA_BIN, LLAMA_BIN, ROOT, Config, ModelSpec
from .progress import parse_load_event


# Xyro Engine: llama-server plus Xyro's memory tiers (engine/, built by scripts/build_engine.ps1).
XYRO_SERVER = ROOT / "engine" / "build" / "xyro" / "bin" / "Release" / "xyro-server.exe"


class ModelError(RuntimeError):
    pass


def effective_ctx(spec: ModelSpec) -> int:
    """Context size the server really gets: each model's own setting (measured per model in
    docs/benchmarks.md; streamed models used to be capped at 8k from the hard-drive days)."""
    return spec.ctx


def cache_key(model_id: str, stable: str, tools: list[dict]) -> str:
    """File name for a model's saved instructions: changes whenever the instructions or tools do."""
    digest = hashlib.sha256((stable + json.dumps(tools, sort_keys=True)).encode("utf-8")).hexdigest()
    return f"{model_id}-{digest[:16]}.bin"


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
        self.cache_dir = cfg.workspace / ".xyro" / "prompt-cache"
        self._restored = False       # this server process already restored saved instructions
        self._save_disabled = False  # llama-server refused to save a slot for this model
        self.grown: set[str] = set()  # models loaded with their bigger memory (max_ctx) right now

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
        use_xyro = spec.engine == "xyro" and XYRO_SERVER.is_file()   # else plain llama-server
        a = [
            str(XYRO_SERVER if use_xyro else LLAMA_BIN / "llama-server.exe"),
            "-m", str(model_file),
            "--host", "127.0.0.1", "--port", str(self.cfg.backend_port),
            "-c", str(self.ctx_size(spec.id, spec)),
            "-fa", "on",
            "--jinja",
            "-t", str(spec.threads),    # default 8 = the P-cores; E-cores can slow generation down
            "--no-webui",
            "--fit-target", "900",      # leave ~0.9 GB VRAM for Windows and the display
            "-np", "1",                 # one chat at a time; its slot is what gets saved to disk
            "--slot-save-path", str(self._cache_folder()),
        ]
        # --fit only runs when neither -ngl nor -ot is given; it then moves the experts
        # to RAM itself and fills the GPU with as many dense layers as fit.
        if spec.kind in ("moe", "moe-streamed") and spec.placement != "fit":
            a += ["-ngl", "all", "-ot", "exps=CPU"]
        if spec.ubatch:
            # For streamed models each prompt batch reads the experts from disk once:
            # bigger batches, fewer passes.
            a += ["-b", str(spec.ubatch), "-ub", str(spec.ubatch)]
        if spec.vision and spec.vision.is_file():
            a += ["--mmproj", str(spec.vision)]
        else:
            a += ["--no-mmproj"]
        if spec.kv_type:                # memory notes at 8-bit: half the size, so a bigger context fits
            a += ["-ctk", spec.kv_type, "-ctv", spec.kv_type]
        if spec.mtp:
            a += ["--spec-type", "draft-mtp"]
            if spec.mtp_file and spec.mtp_file.is_file():
                a += ["-md", str(spec.mtp_file)]
        if use_xyro:
            a += spec.engine_args
        return a

    def ctx_size(self, model_id: str, spec: ModelSpec | None = None) -> int:
        """The memory the model has now: its grown size after grow(), else its normal size."""
        spec = spec or self.cfg.models[model_id]
        return spec.max_ctx if model_id in self.grown and spec.max_ctx > spec.ctx else effective_ctx(spec)

    def can_grow(self, spec: ModelSpec) -> bool:
        return spec.max_ctx > effective_ctx(spec) and spec.id not in self.grown

    async def grow(self, model_id: str) -> bool:
        """Reload the loaded model with its bigger memory (a chat outgrew the normal size)."""
        spec = self.cfg.models[model_id]
        async with self._lock:
            if not self.can_grow(spec) or self.current != model_id:
                return False
            self.grown.add(model_id)
            await self._stop(keep_size=True)
            await self._start(spec)
            return True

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

    # --- saved instructions ------------------------------------------------
    def _cache_folder(self) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self.cache_dir

    async def restore_prompt(self, key: str) -> bool:
        """Load saved instructions into the model's slot, once per server start."""
        if self._restored:
            return False
        self._restored = True  # only the first request after loading may restore: later the slot is warm
        if not (self.cache_dir / key).is_file():
            return False
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5)) as client:
                r = await client.post(f"{self.base_url}/slots/0?action=restore", json={"filename": key})
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def save_prompt(self, key: str) -> None:
        """Save what the model has read to disk, if these instructions aren't saved yet."""
        if self._save_disabled or (self.cache_dir / key).is_file():
            return
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5)) as client:
                r = await client.post(f"{self.base_url}/slots/0?action=save", json={"filename": key})
            if r.status_code != 200:
                self._save_disabled = True
                self._note(f"prompt cache: saving refused ({r.status_code}): {r.text[:300]}")
        except httpx.HTTPError as e:
            self._save_disabled = True
            self._note(f"prompt cache: saving failed: {e}")

    def _note(self, line: str) -> None:
        with open(self.cache_dir / "notes.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {self.current}: {line}\n")

    # --- internals -------------------------------------------------------
    def _alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    async def _start(self, spec: ModelSpec) -> None:
        env = dict(os.environ)
        env["PATH"] = f"{CUDA_BIN};{LLAMA_BIN};{env.get('PATH', '')}"
        log = open(self.log_path, "w", encoding="utf-8", errors="replace")
        self.state, self.current, self.error = "loading", spec.id, ""
        self._load = {"stage": "starting", "fraction": 0.0, "started": time.monotonic()}
        self._restored = self._save_disabled = False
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

    async def _stop(self, keep_size: bool = False) -> None:
        if not keep_size and self.current:
            self.grown.discard(self.current)          # next time it loads at its normal size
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
