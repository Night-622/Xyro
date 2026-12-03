"""Image -> 3D model (.glb with vertex colours) with TripoSR (MIT, about 6 GB VRAM).

Run in the separate .venv-3d environment (PyTorch):
    python triposr_run.py <image> <out.glb> <model_dir>

TripoSR imports `torchmcubes`, which has to be compiled with CUDA and is fragile on
Windows. A stand-in module backed by the prebuilt PyMCubes package is installed
under that name first, so the vendored TripoSR code runs unchanged.
"""
from __future__ import annotations

import sys
import time
import types
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent


def install_mcubes_shim() -> None:
    import mcubes

    def marching_cubes(level: torch.Tensor, threshold: float):
        verts, faces = mcubes.marching_cubes(level.detach().cpu().numpy(), threshold)
        # torchmcubes returns (z, y, x); TripoSR swaps the axes back afterwards.
        verts = np.ascontiguousarray(verts[:, ::-1])
        return torch.from_numpy(verts).float(), torch.from_numpy(faces.astype(np.int64))

    shim = types.ModuleType("torchmcubes")
    shim.marching_cubes = marching_cubes
    sys.modules["torchmcubes"] = shim


def main(src: str, out: str, model_dir: str) -> None:
    t0 = time.time()
    install_mcubes_shim()
    sys.path.insert(0, str(HERE / "TripoSR"))
    import rembg
    from tsr.system import TSR
    from tsr.utils import remove_background, resize_foreground

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"loading TripoSR on {device}...", flush=True)
    model = TSR.from_pretrained(model_dir, config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    model.to(device)

    print("removing background...", flush=True)
    image = remove_background(Image.open(src).convert("RGB"), rembg.new_session())
    image = resize_foreground(image, 0.85)
    arr = np.asarray(image).astype(np.float32) / 255.0
    arr = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5   # grey background
    image = Image.fromarray((arr * 255.0).astype(np.uint8))

    print("reconstructing...", flush=True)
    with torch.no_grad():
        codes = model([image], device=device)
    print("extracting mesh...", flush=True)
    mesh = model.extract_mesh(codes, True, resolution=256)[0]
    if mesh.is_volume and mesh.volume < 0:     # make sure faces point outwards
        mesh.invert()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    mesh.export(out)
    print(f"saved {out}: {len(mesh.vertices):,} vertices, {len(mesh.faces):,} faces in {time.time() - t0:.0f}s",
          flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
