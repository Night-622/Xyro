"""Blender: the script check, building with the xb kit, the 4-view preview, and scoring against a picture."""
import asyncio
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from tests.test_selfedit import make_ctx
from xyro.tools import ALL_TOOLS, tools_for
from xyro.tools.blender import blender, blender_compare, find_blender, script_worries

needs_blender = pytest.mark.skipif(find_blender() is None, reason="Blender isn't installed")


def test_model_scripts_pass_the_check():
    assert script_worries("reset()\nb = box('a', (1, 1, 1), bevel=0.01)\nb.location.x = 2\n"
                          "import math\nfor k in range(3):\n    sphere(f's{k}', 0.1, at=(k, 0, 0))\n") == []


def test_anything_beyond_modelling_is_flagged():
    assert script_worries("import os\nos.remove('x')") == ["imports os"]
    w = script_worries("bpy.ops.wm.save_as_mainfile(filepath='C:/x.blend')\nopen('x', 'w')\n().__class__")
    assert "uses open()" in w and "uses .wm" in w and "touches .__class__" in w
    assert script_worries("x = (") [0].startswith("syntax error")


def test_every_model_gets_the_blender_tools():
    for media in (True, False):
        names = {t.name for t in tools_for(media, plan_mode=False)}
        assert {"blender", "blender_compare"} <= names
    assert ALL_TOOLS["blender_compare"].read_only and not ALL_TOOLS["blender"].read_only


def _picture(path: Path, w: float, h: float, bg=(255, 255, 255), fg=(200, 40, 40)):
    """A straight-on 'photo' of a w x h rectangle on a plain background."""
    img = np.zeros((400, 400, 3), np.uint8)
    img[:] = bg
    s = 300 / max(w, h)
    pw, ph = int(w * s), int(h * s)
    img[200 - ph // 2:200 + ph // 2, 200 - pw // 2:200 + pw // 2] = fg
    Image.fromarray(img).save(path)


@needs_blender
def test_build_preview_and_a_failed_script_keeps_the_last_good_file(tmp_path):
    ctx, asked = make_ctx(tmp_path)
    r = asyncio.run(blender(ctx, "reset()\nbox('crate', (0.5, 0.5, 0.5), at=(0, 0, 0.25), bevel=0.02, color='#8b5a2b')",
                            file="3d/crate"))
    assert not r.is_error, r.text
    blend = ctx.workspace / "3d" / "crate.blend"
    assert blend.is_file() and "crate: size (0.5, 0.5, 0.5)" in r.text and asked == []
    assert len(r.images) == 1 and Image.open(r.images[0]).size == (1024, 1024)
    before = blend.stat().st_mtime_ns
    bad = asyncio.run(blender(ctx, "reset()\nbox('a', (1, 1, 1))\nspher('b', r=0.5)", file="3d/crate"))
    assert bad.is_error and "Line 3" in bad.text and "spher" in bad.text
    assert blend.stat().st_mtime_ns == before


@needs_blender
def test_a_script_doing_more_than_modelling_asks_first(tmp_path):
    ctx, asked = make_ctx(tmp_path, answer=False)
    r = asyncio.run(blender(ctx, "import os\nreset()", file="3d/x"))
    assert r.is_error and asked and asked[0][0] == "command"
    assert not (ctx.workspace / "3d" / "x.blend").exists()


@needs_blender
def test_compare_scores_shape_and_names_the_problem(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    _picture(ctx.workspace / "tall.png", 0.5, 1.0)
    asyncio.run(blender(ctx, "reset()\nbox('b', (0.5, 0.3, 1.0), at=(0, 0, 0.5))", file="3d/b", preview=False))
    good = asyncio.run(blender_compare(ctx, "tall.png", file="3d/b"))
    assert not good.is_error and "Excellent" in good.text and good.images
    asyncio.run(blender(ctx, "reset()\nbox('b', (1.0, 0.3, 1.0), at=(0, 0, 0.5))", file="3d/b", preview=False))
    wide = asyncio.run(blender_compare(ctx, "tall.png", file="3d/b"))
    assert "too WIDE" in wide.text and int(wide.text.split(": ")[1].split("%")[0]) < 70


@needs_blender
def test_a_round_object_comes_back_from_its_picture(tmp_path):
    """profile() reads a side picture, lathe() spins it: the result matches the picture."""
    ctx, _ = make_ctx(tmp_path)
    img = np.full((400, 400, 3), 240, np.uint8)
    for y in range(60, 360):                      # a bottle-ish outline: wide body, narrow neck
        half = 70 if y > 160 else 25 + (y - 60) * 45 // 100
        img[y, 200 - half:200 + half] = (30, 90, 160)
    Image.fromarray(img).save(ctx.workspace / "bottle.png")
    r = asyncio.run(blender(ctx, "reset()\nlathe('bottle', profile('bottle.png', height=0.3), color='#1e5aa0')",
                            file="3d/bottle", preview=False))
    assert not r.is_error, r.text
    c = asyncio.run(blender_compare(ctx, "bottle.png", file="3d/bottle"))
    assert int(c.text.split(": ")[1].split("%")[0]) >= 90, c.text


@needs_blender
def test_files_are_only_saved_inside_xyro_files(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    outside = tmp_path / "elsewhere" / "x.glb"
    r = asyncio.run(blender(ctx, f"reset()\nbox('a')\nexport({str(outside)!r})", file="3d/a", preview=False))
    assert r.is_error and "Can only save inside" in r.text and not outside.exists()
    ok = asyncio.run(blender(ctx, "reset()\nbox('a')\nexport('3d/a.glb')", file="3d/a", preview=False))
    assert not ok.is_error and (ctx.workspace / "3d" / "a.glb").is_file()


@needs_blender
def test_stack_on_top_and_fit_need_no_height_maths(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    code = ("reset()\nbox('base', (0.3, 0.3, 0.03), at=(0, 0, 5))\ncone('body', 0.13, 0.03, 0.6, at=(0, 0, -2))\n"
            "sphere('tip', 0.03, at=(0, 0, 9))\nstack(['base', 'body', 'tip'], sink=0.01)\n"
            "print('TOP', round(top_of('tip'), 3))\nfit(height=0.7)\nprint('H', size_of()[2])")
    r = asyncio.run(blender(ctx, code, file="3d/cone", preview=False))
    assert not r.is_error, r.text
    assert "TOP 0.67" in r.text and "H 0.7" in r.text and "floats" not in r.text


@needs_blender
def test_a_floating_part_is_called_out(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    r = asyncio.run(blender(ctx, "reset()\nbox('base', (0.3, 0.3, 0.03), at=(0, 0, 0.015))\n"
                                 "cone('body', 0.13, 0.03, 0.6, at=(0, 0, 0.5))", file="3d/c", preview=False))
    assert "WARNING" in r.text and "body floats" in r.text and "0.17" in r.text


@needs_blender
def test_the_chat_remembers_its_file_and_its_pictures(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    _picture(ctx.workspace / "tall.png", 0.5, 1.0)
    first = asyncio.run(blender(ctx, "reset()\nbox('b', (1.0, 0.3, 1.0), at=(0, 0, 0.5))", file="3d/tall",
                                compare=["tall.png front"]))
    assert "too WIDE" in first.text and len(first.images) == 2
    again = asyncio.run(blender(ctx, "reset()\nbox('b', (0.5, 0.3, 1.0), at=(0, 0, 0.5))"))   # no file, no compare
    assert "tall.blend" in again.text and "Excellent" in again.text and "Every view is at 90%" in again.text
    bad = asyncio.run(blender(ctx, "reset()", compare=["nope.png front"]))
    assert bad.is_error and "No picture" in bad.text


@needs_blender
def test_no_progress_gets_a_switch_method_note_with_code(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    _picture(ctx.workspace / "tall.png", 0.5, 1.0)
    texts = []
    for w in (1.0, 1.01, 0.99, 1.0):                     # nudging numbers, never getting closer
        r = asyncio.run(blender(ctx, f"reset()\nbox('b', ({w}, 0.3, 1.0), at=(0, 0, 0.5))", file="3d/n",
                                compare=["tall.png front"], preview=False))
        texts.append(r.text)
    assert all("STUCK" not in t for t in texts[:3])
    assert "STUCK" in texts[3] and 'from_picture("model", "tall.png", height=1.000)' in texts[3]


@needs_blender
def test_from_picture_builds_a_coloured_model_with_separate_handles(tmp_path):
    import shutil
    ctx, _ = make_ctx(tmp_path)
    shutil.copy(Path(__file__).parent / "fixtures" / "blender" / "trophy-front.png", ctx.workspace / "t.png")
    r = asyncio.run(blender(ctx, "reset()\nps = from_picture('trophy', 't.png', height=0.3)\nprint('N', len(ps))",
                            file="3d/t", compare=["t.png front"], preview=False))
    assert not r.is_error, r.text
    assert "trophy_side" in r.text                                  # handles are their own parts
    assert int(r.text.split("from the front: ")[1].split("%")[0]) >= 90
    assert len({line.split(", ")[-1] for line in r.text.splitlines() if line.startswith("- trophy")}) >= 3  # colours


@needs_blender
def test_two_pictures_of_an_open_frame_give_a_carved_coloured_model(tmp_path):
    import shutil
    ctx, _ = make_ctx(tmp_path)
    walk = Path(__file__).parents[1] / "skills" / "blender" / "walkthroughs"
    for v in ("front", "right"):
        shutil.copy(walk / f"03-chair-{v}.png", ctx.workspace / f"c-{v}.png")
    r = asyncio.run(blender(ctx, "reset()\nfrom_picture('chair', 'c-front.png', height=0.9, side='c-right.png')",
                            file="3d/c", compare=["c-front.png front", "c-right.png right"], preview=False))
    assert not r.is_error, r.text
    import re
    scores = [int(x) for x in re.findall(r"from the \w+: (\d+)%", r.text)]
    assert len(scores) == 2 and min(scores) >= 90, r.text
    colours = {line.split(", ")[-1] for line in r.text.splitlines() if line.startswith("- chair")}
    assert len(colours) >= 2                       # wood and the blue cushion


@needs_blender
def test_refining_keeps_the_best_script_and_shapes_can_be_swapped(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    _picture(ctx.workspace / "tall.png", 0.5, 1.0)
    good = asyncio.run(blender(ctx, "reset()\nbox('b', (0.5, 0.3, 1.0), at=(0, 0, 0.5))", file="3d/k",
                               compare=["tall.png front"], preview=False))
    assert "Best so far" in good.text and (ctx.workspace / "3d" / "k-best.py").is_file()
    worse = asyncio.run(blender(ctx, "reset()\nbox('b', (1.0, 0.3, 1.0), at=(0, 0, 0.5), smooth=True)\n"
                                     "make_round('b')", preview=False))
    assert not worse.is_error and "WORSE" in worse.text and "still holds" in worse.text
    assert (ctx.workspace / "3d" / "k-try.blend").is_file()          # the passing model stays in k.blend
    kept = asyncio.run(blender_compare(ctx, "tall.png", file="3d/k"))
    assert "Excellent" in kept.text, kept.text
    assert "has no option smooth" in worse.text and "b: size (0.65, 0.65, 1.0)" in worse.text, worse.text


@needs_blender
def test_the_quick_card_comes_with_the_first_run_and_with_raw_bpy(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    first = asyncio.run(blender(ctx, "reset()\nbox('a', at=(cos(0), 0, 0))", file="3d/q", preview=False))
    assert not first.is_error and "xb QUICK CARD" in first.text
    second = asyncio.run(blender(ctx, "reset()\nbox('a')", preview=False))
    assert "QUICK CARD" not in second.text
    raw = asyncio.run(blender(ctx, "reset()\nbpy.ops.mesh.primitive_cylinder_r(radius=1)", preview=False))
    assert raw.is_error and "QUICK CARD" in raw.text


@needs_blender
def test_a_far_off_first_try_gets_the_picture_line_at_once(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    _picture(ctx.workspace / "tall.png", 0.5, 1.0)
    _picture(ctx.workspace / "tall-r.png", 0.3, 1.0)
    r = asyncio.run(blender(ctx, "reset()\nbox('b', (3.0, 0.3, 0.3), at=(0, 0, 0.15))", file="3d/f",
                            compare=["tall.png front", "tall-r.png right"], preview=False))
    assert "FAR OFF" in r.text and 'side="tall-r.png"' in r.text, r.text
    again = asyncio.run(blender(ctx, "reset()\nbox('b', (3.0, 0.3, 0.3), at=(0, 0, 0.15))", preview=False))
    assert "FAR OFF" not in again.text                 # only once, on the first run
