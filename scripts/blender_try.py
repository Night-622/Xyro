"""Run a Blender model script with Xyro's `blender` tool, outside a chat, and print what Xyro would see.

  python scripts/blender_try.py SCRIPT.py [OUT.blend] [--ws FOLDER] [--compare PICTURE VIEW]...

The preview picture's path is printed on the last line ("PREVIEW: ..."), compare pictures as "COMPARE: ...".
Relative paths in the script (pictures, exports) are read from --ws (default: the script's folder).
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xyro.config import Config  # noqa: E402
from xyro.tools.base import ToolContext  # noqa: E402
from xyro.tools.blender import blender, blender_compare  # noqa: E402


async def _yes(*a, **k):
    return True


async def _quiet(ev):
    pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("blend", nargs="?")
    ap.add_argument("--ws")
    ap.add_argument("--compare", nargs=2, action="append", metavar=("PICTURE", "VIEW"), default=[])
    a = ap.parse_args()
    script = Path(a.script).resolve()
    ws = Path(a.ws).resolve() if a.ws else script.parent
    blend = Path(a.blend).resolve() if a.blend else ws / f"{script.stem}.blend"
    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=_yes, emit=_quiet)
    r = asyncio.run(blender(ctx, script.read_text(encoding="utf-8"), file=str(blend)))
    print(r.text)
    if r.is_error:
        return 1
    for pic, view in a.compare:
        c = asyncio.run(blender_compare(ctx, str(Path(pic).resolve()), file=str(blend), view=view))
        print("\n" + c.text)
        for img in c.images:
            print("COMPARE:", img)
    for img in r.images:
        print("PREVIEW:", img)
    return 0


if __name__ == "__main__":
    sys.exit(main())
