"""Image, video and 3D: make them, and look at them.

Making uses separate creator models (downloaded to C:\\XyroModels\\media):
  image  Z-Image-Turbo Q4_K   + Qwen3-4B text encoder + FLUX VAE   (stable-diffusion.cpp)
  video  Wan2.2 TI2V 5B Q4_K_M + umt5-xxl encoder + Wan2.2 VAE    (stable-diffusion.cpp)
  3D     TripoSR (image -> textured mesh .glb), in its own Python 3.13 environment

The GPU has 8 GB, so the chat model is paused while a creator runs, then resumed.
"""
from __future__ import annotations

import asyncio
import re
import subprocess
import time
from pathlib import Path

from ..config import CUDA_BIN, MEDIA_DIR, ROOT, SD_BIN
from ..progress import kill_tree, wait_or_stop
from .base import Tool, ToolContext, ToolResult, i, params, s

IMG = MEDIA_DIR / "image"
VID = MEDIA_DIR / "video"
TRIPOSR_PY = ROOT / ".venv-3d" / "Scripts" / "python.exe"
TRIPOSR_RUN = ROOT / "xyro" / "media3d" / "triposr_run.py"


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _out_path(ctx: ToolContext, folder: str, stem: str, ext: str) -> Path:
    d = ctx.workspace / folder
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:40] or "xyro"
    return d / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}{ext}"


async def _run(ctx: ToolContext, args: list[str], label: str, timeout: int) -> tuple[int, str]:
    """Run a creator process with the chat model paused, streaming progress lines to the site."""
    import os
    env = dict(os.environ)
    env["PATH"] = f"{CUDA_BIN};{SD_BIN};{env.get('PATH', '')}"
    resume = await ctx.models.pause() if ctx.models else None
    await ctx.emit({"type": "progress", "text": f"{label}: chat model paused to free the GPU..."})
    tail: list[str] = []
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW)
        last = 0.0
        async def pump():
            nonlocal last
            async for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").rstrip()
                tail.append(line); del tail[:-40]
                if time.monotonic() - last > 2 and line:
                    last = time.monotonic()
                    await ctx.emit({"type": "progress", "text": f"{label}: {line[-160:]}"})
        ended = await wait_or_stop(asyncio.gather(pump(), proc.wait()), ctx.stop_event, timeout)
        if ended == "done":
            code = proc.returncode
        else:
            await asyncio.to_thread(kill_tree, proc.pid)
            code = -1
            tail.append("stopped by the user" if ended == "stopped" else f"timed out after {timeout}s")
    finally:
        if ctx.stopped:                  # the next message loads the model; Stop shouldn't wait for it
            await ctx.emit({"type": "progress", "text": f"{label}: stopped"})
        else:
            await ctx.emit({"type": "progress", "text": f"{label}: done, reloading the chat model..."})
            await ctx.models.resume(resume) if ctx.models else None
    return code, "\n".join(tail[-15:])


# --- make --------------------------------------------------------------------
async def generate_image(ctx: ToolContext, prompt: str, width: int = 1024, height: int = 1024,
                         steps: int = 8, seed: int = -1, file_name: str = "") -> ToolResult:
    out = ctx.resolve(file_name) if file_name else _out_path(ctx, "images", prompt, ".png")
    if not await ctx.allow_write(out, "Save image"):
        return ToolResult("The user declined.", is_error=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    args = [str(SD_BIN / "sd-cli.exe"),
            "--diffusion-model", str(IMG / "z_image_turbo-Q4_K.gguf"),
            "--vae", str(IMG / "split_files" / "vae" / "ae.safetensors"),
            "--llm", str(IMG / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
            "-p", prompt, "--cfg-scale", "1.0", "--steps", str(steps),
            "-W", str(_r16(width)), "-H", str(_r16(height)), "-s", str(seed),
            "--flash-attn", "auto,diffusion=on", "-o", str(out)]
    code, log = await _run(ctx, args, "Image", timeout=900)
    if code != 0 or not out.exists():
        return ToolResult(f"Image generation failed (code {code}):\n{log}", is_error=True)
    return ToolResult(f"Saved image {out}", files=[str(out)], images=[str(out)])


async def generate_video(ctx: ToolContext, prompt: str, seconds: float = 2.0, width: int = 832,
                         height: int = 480, start_image: str = "", seed: int = -1, file_name: str = "") -> ToolResult:
    out = ctx.resolve(file_name) if file_name else _out_path(ctx, "videos", prompt, ".mp4")
    if not await ctx.allow_write(out, "Save video"):
        return ToolResult("The user declined.", is_error=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = max(9, min(121, int(seconds * 24) // 4 * 4 + 1))     # Wan wants 4n+1 frames at 24 fps
    raw = out.with_suffix(".avi")
    args = [str(SD_BIN / "sd-cli.exe"), "-M", "vid_gen",
            "--diffusion-model", str(VID / "Wan2.2-TI2V-5B-Q4_K_M.gguf"),
            "--vae", str(VID / "split_files" / "vae" / "wan2.2_vae.safetensors"),
            "--t5xxl", str(VID / "umt5-xxl-encoder-Q4_K_M.gguf"),
            "-p", prompt, "--cfg-scale", "5.0", "--sampling-method", "euler", "--steps", "20",
            "-W", str(_r16(width)), "-H", str(_r16(height)), "--video-frames", str(frames),
            "--flow-shift", "5.0", "-s", str(seed), "--backend", "te=cpu", "--flash-attn", "auto,diffusion=on", "--vae-tiling",
            "-o", str(raw)]
    if start_image:
        args += ["-i", str(ctx.resolve(start_image))]
    code, log = await _run(ctx, args, "Video", timeout=7200)
    produced = raw if raw.exists() else next(iter(sorted(raw.parent.glob(raw.stem + "*"))), None)
    if code != 0 or produced is None:
        return ToolResult(f"Video generation failed (code {code}):\n{log}", is_error=True)
    if produced.suffix.lower() != ".mp4":                       # browsers play mp4 (H.264)
        conv = await asyncio.to_thread(subprocess.run, [_ffmpeg(), "-y", "-i", str(produced), "-c:v", "libx264",
                                       "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)],
                                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        if conv.returncode == 0:
            produced.unlink(missing_ok=True)
            produced = out
    return ToolResult(f"Saved video {produced} ({frames} frames)", files=[str(produced)])


async def generate_3d(ctx: ToolContext, image: str = "", prompt: str = "", file_name: str = "") -> ToolResult:
    if not TRIPOSR_PY.exists():
        return ToolResult("The 3D creator (TripoSR) isn't installed yet.", is_error=True)
    if not image and not prompt:
        return ToolResult("Give an image path, or a prompt to make a reference image first.", is_error=True)
    if not image:  # text -> image -> 3D
        r = await generate_image(ctx, f"{prompt}, single object, centered, full view, plain white background, "
                                      f"soft studio lighting, no shadow", 1024, 1024)
        if r.is_error:
            return r
        image = r.files[0]
    src = ctx.resolve(image)
    out = ctx.resolve(file_name) if file_name else _out_path(ctx, "3d", Path(src).stem, ".glb")
    if not await ctx.allow_write(out, "Save 3D model"):
        return ToolResult("The user declined.", is_error=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    code, log = await _run(ctx, [str(TRIPOSR_PY), str(TRIPOSR_RUN), str(src), str(out),
                                 str(MEDIA_DIR / "3d" / "TripoSR")], "3D", timeout=1800)
    if code != 0 or not out.exists():
        return ToolResult(f"3D generation failed (code {code}):\n{log}", is_error=True)
    return ToolResult(f"Saved 3D model {out} (from {src})", files=[str(src), str(out)])


# --- look --------------------------------------------------------------------
async def look_at_video(ctx: ToolContext, path: str, frames: int = 6) -> ToolResult:
    p = ctx.resolve(path)
    if not p.is_file():
        return ToolResult(f"No such video: {p}", is_error=True)
    frames = max(1, min(frames, 12))
    tmp = ctx.workspace / ".xyro" / "frames" / p.stem
    tmp.mkdir(parents=True, exist_ok=True)
    for old in tmp.glob("*.jpg"):
        old.unlink()
    probe = await asyncio.to_thread(subprocess.run, [_ffmpeg(), "-i", str(p)], capture_output=True, text=True,
                                    errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe.stderr)
    dur = (int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])) if m else 10.0
    r = await asyncio.to_thread(subprocess.run, [_ffmpeg(), "-y", "-i", str(p), "-vf",
                                f"fps={frames / max(dur, 0.1):.4f},scale=768:-2", "-frames:v", str(frames),
                                str(tmp / "f%02d.jpg")], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    shots = sorted(str(f) for f in tmp.glob("*.jpg"))
    if not shots:
        return ToolResult(f"Could not read frames from {p}.", is_error=True)
    return ToolResult(f"{p.name}: {dur:.1f}s long. {len(shots)} evenly spaced frames attached, in order.",
                      images=shots)


async def inspect_3d(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.resolve(path)
    if not p.is_file():
        return ToolResult(f"No such file: {p}", is_error=True)
    try:
        import trimesh
    except ImportError:
        return ToolResult("trimesh isn't installed.", is_error=True)
    scene = await asyncio.to_thread(trimesh.load, str(p), force="scene")
    lines = [f"{p.name}: {len(scene.geometry)} mesh(es)"]
    for name, g in list(scene.geometry.items())[:20]:
        v = getattr(g, "vertices", [])
        f = getattr(g, "faces", [])
        lines.append(f"- {name}: {len(v):,} vertices, {len(f):,} faces")
    ext = scene.extents if len(scene.geometry) else None
    if ext is not None:
        lines.append(f"Size (x, y, z): {ext[0]:.3f} × {ext[1]:.3f} × {ext[2]:.3f}, "
                     f"centre {[round(c, 3) for c in scene.centroid]}")
    return ToolResult("\n".join(lines), files=[str(p)])


def _r16(n: int) -> int:
    return max(256, min(2048, int(n) // 16 * 16))


TOOLS = [
    Tool("generate_image", "Make a new image from a text prompt (about 30-60 s). Saved in Xyro Files/images.",
         params(["prompt"], prompt=s("detailed description"), width=i("px, default 1024"),
                height=i("px, default 1024"), steps=i("default 8"), seed=i("-1 = random"),
                file_name=s("optional path")), generate_image, media=True),
    Tool("generate_video", "Make a short video clip (24 fps) from a prompt, optionally starting from an image. "
         "Slow: several minutes per second of video.",
         params(["prompt"], prompt=s("what happens in the clip"), seconds={"type": "number",
                "description": "length, 0.5-5, default 2"}, width=i("default 832"), height=i("default 480"),
                start_image=s("optional first-frame image"), seed=i("-1 = random"), file_name=s("optional path")),
         generate_video, media=True),
    Tool("generate_3d", "Make a 3D model (.glb with colours) from an image, or from a prompt "
         "(makes a reference image first). Saved in Xyro Files/3d.",
         params([], image=s("image of ONE object"), prompt=s("used if no image"), file_name=s("optional path")),
         generate_3d, media=True),
    Tool("look_at_video", "Look at a video by pulling evenly spaced frames from it.",
         params(["path"], path=s("video file"), frames=i("1-12, default 6")), look_at_video, read_only=True,
         media=True),
    Tool("inspect_3d", "Read a 3D file (.glb .gltf .obj .stl .ply .fbx...) and report meshes, sizes and counts.",
         params(["path"], path=s("3D file")), inspect_3d, read_only=True, media=True),
]
