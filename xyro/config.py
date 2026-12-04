"""Loads config/xyro.toml and knows where everything lives on this PC."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config" / "xyro.toml"

LLAMA_BIN = ROOT / "engine" / "build" / "baseline" / "bin" / "Release"
SD_BIN = ROOT / "engine" / "build" / "sd" / "bin" / "Release"
MEDIA_DIR = Path(r"C:\XyroModels\media")
# CUDA 13 keeps its runtime DLLs in bin\x64 (older versions used bin).
CUDA_BIN = Path(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5\bin\x64")


@dataclass
class ModelSpec:
    id: str
    display: str
    command: str
    file: Path
    kind: str
    role: str
    ctx: int
    media: bool = False          # may create images / video / 3D
    vision: Path | None = None   # mmproj file, lets the model see images
    # MoE placement: "experts-in-ram" forces every dense weight onto the GPU and the
    # experts into RAM; "fit" lets llama.cpp's --fit choose, for models whose dense
    # weights alone outgrow the GPU (Xyro Ultra: 21 GiB).
    placement: str = "experts-in-ram"
    ubatch: int | None = None    # prompt batch size (-b/-ub); bigger = fewer passes over streamed experts
    threads: int = 8             # CPU threads; 8 = the P-cores
    engine: str = "llama"        # "xyro": run with Xyro Engine (xyro-server) when it is built
    engine_args: list[str] = field(default_factory=list)   # extra arguments for xyro-server only
    mtp: bool = False            # the model file has multi-token-prediction layers: use them to write faster
    mtp_file: Path | None = None  # or a separate MTP head file (loaded as the draft model with -md)
    kv_type: str = ""            # KV cache ("memory notes") type, e.g. "q8_0": half of f16, for a bigger context
    max_ctx: int = 0             # memory it grows to when a chat needs it (reloads the model); 0 = never grows

    def main_file(self) -> Path | None:
        """The GGUF to load: the file itself, or the first shard of a split model."""
        if self.file.is_file():
            return self.file
        if self.file.is_dir():
            shards = sorted(self.file.glob("*-00001-of-*.gguf")) or sorted(self.file.glob("*.gguf"))
            return shards[0] if shards else None
        return None

    def available(self) -> bool:
        f = self.main_file()
        if f is None:
            return False
        parts = [f]
        if self.file.is_dir():  # split model: every shard must be fully downloaded
            import re
            m = re.search(r"-of-(\d+)\.gguf$", f.name)
            parts = sorted(self.file.glob("*-of-*.gguf"))
            if m and len(parts) < int(m.group(1)):
                return False
        for p in parts:  # a file still being copied or downloaded is locked on Windows
            try:
                with open(p, "rb"):
                    pass
            except OSError:
                return False
        return True


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8800
    backend_port: int = 8801
    vram_gb: float = 8
    ram_gb: float = 32
    cpu_threads: int = 16
    workspace: Path = Path.home() / "Documents" / "Xyro Files"
    recall_dir: Path | None = Path(r"E:\XyroRecall")   # the archive ("HDD"); falls back to .xyro/recall
    models: dict[str, ModelSpec] = field(default_factory=dict)
    default_model: str = "xyro"


def load(path: Path | None = None) -> Config:
    raw = tomllib.loads((path or CONFIG_FILE).read_text(encoding="utf-8"))
    hw, srv = raw.get("hardware", {}), raw.get("server", {})
    cfg = Config(
        host=srv.get("host", "127.0.0.1"),
        port=int(srv.get("port", 8800)),
        backend_port=int(srv.get("backend_port", 8801)),
        vram_gb=float(hw.get("vram_gb", 8)),
        ram_gb=float(hw.get("ram_gb", 32)),
        cpu_threads=int(hw.get("cpu_threads", 16)),
        default_model=raw.get("default_model", "xyro"),
    )
    if raw.get("recall_dir"):
        cfg.recall_dir = Path(os.path.expandvars(raw["recall_dir"]))
    if "workspace" in raw:
        cfg.workspace = Path(os.path.expandvars(raw["workspace"]))
    for mid, m in raw.get("models", {}).items():
        cfg.models[mid] = ModelSpec(
            id=mid,
            display=m["display"],
            command=m["command"],
            file=Path(m["file"]),
            kind=m.get("kind", "dense"),
            role=m.get("role", ""),
            ctx=int(m.get("ctx", 8192)),
            media=bool(m.get("media", False)),
            vision=Path(m["vision"]) if m.get("vision") else None,
            placement=m.get("placement", "experts-in-ram"),
            ubatch=int(m["ubatch"]) if m.get("ubatch") else None,
            threads=int(m.get("threads", 8)),
            engine=str(m.get("engine", "llama")),
            engine_args=[str(x) for x in m.get("engine_args", [])],
            mtp=bool(m.get("mtp", False)),
            mtp_file=Path(m["mtp_file"]) if m.get("mtp_file") else None,
            kv_type=str(m.get("kv_type", "")),
            max_ctx=int(m.get("max_ctx", 0)),
        )
    cfg.workspace.mkdir(parents=True, exist_ok=True)
    return cfg
