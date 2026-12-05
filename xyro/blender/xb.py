"""xb: Xyro's helper kit for building 3D models in Blender (runs INSIDE Blender, imported by the
`blender` tool before the model's script). Short, forgiving calls that each make one finished part.

Conventions: metres, Z is up, the object's FRONT faces -Y (towards the front camera).
  front view: looking along +Y, image right = +X, image up = +Z
  right view: looking along -X, image right = +Y, image up = +Z
  top view:   looking down -Z,  image right = +X, image up = +Y
Every maker takes name= first and returns the Blender object, so parts can be changed later with
get("name"). Files are only written inside the allowed folders (Xyro Files / the project folder).
"""
from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

__all__ = [
    "reset", "box", "cylinder", "cone", "sphere", "torus", "lathe", "extrude", "tube", "hull_from_views",
    "outline", "profile", "bevel", "smooth", "flat", "mirror", "array", "radial", "solidify", "cut", "union",
    "intersect", "join", "color", "move", "rotate", "scale", "apply", "duplicate", "ground", "get", "delete",
    "parts", "size_of", "save", "export", "report", "random", "math", "Vector", "on_top", "stack", "fit",
    "from_picture",
    "top_of", "bottom_of",
]

_ROOTS: list[Path] = []
_WORKSPACE = Path.cwd()


def _setup(roots: list[str], workspace: str) -> None:
    global _WORKSPACE
    _ROOTS[:] = [Path(r).resolve() for r in roots]
    _WORKSPACE = Path(workspace).resolve()


def _path(p: str, write: bool = False) -> Path:
    q = Path(p)
    q = (q if q.is_absolute() else _WORKSPACE / q).resolve()
    if write and _ROOTS and not any(q == r or r in q.parents for r in _ROOTS):
        raise PermissionError(f"Can only save inside {', '.join(map(str, _ROOTS))} (not {q})")
    return q


# --- scene -----------------------------------------------------------------------------------
def reset() -> None:
    """Empty the scene (objects, meshes, materials). Start every full build with this."""
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.curves, bpy.data.cameras, bpy.data.lights):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)


def _link(name: str, mesh) -> bpy.types.Object:
    old = bpy.data.objects.get(name)
    if old is not None:                      # building the same part again replaces it
        bpy.data.objects.remove(old, do_unlink=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _from_bm(name: str, bm: bmesh.types.BMesh, at, rot, col) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = _link(name, me)
    obj.location = Vector(at)
    obj.rotation_euler = Euler([math.radians(a) for a in rot])
    if col is not None:
        color(obj, col)
    return obj


def get(name: str) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise KeyError(f"No part named {name!r}. Parts: {[o.name for o in parts()]}")
    return obj


def _obj(o) -> bpy.types.Object:
    return get(o) if isinstance(o, str) else o


def parts() -> list:
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def delete(o) -> None:
    bpy.data.objects.remove(_obj(o), do_unlink=True)


# --- primitives ---------------------------------------------------------------------------
def box(name: str, size=(1, 1, 1), at=(0, 0, 0), rot=(0, 0, 0), bevel: float = 0.0, color=None):
    """A box of size (x, y, z) centred on at. bevel rounds its edges (metres)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    obj = _from_bm(name, bm, at, rot, color)
    if bevel:
        _bevel_mod(obj, bevel, 3)
        _bake(obj)
        flat(obj, 35)
    return obj


def _bake(obj):
    """Turn the part's modifiers into real geometry, keeping where it is."""
    if obj.modifiers:
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
        old = obj.data
        obj.modifiers.clear()
        obj.data = me
        if old.users == 0:
            bpy.data.meshes.remove(old)
    return obj


def cylinder(name: str, r: float = 0.5, h: float = 1.0, at=(0, 0, 0), rot=(0, 0, 0), verts: int = 48,
             r2: float | None = None, bevel: float = 0.0, color=None):
    """Upright cylinder (along Z) of radius r and height h centred on at. r2 = top radius (a cone)."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r,
                          radius2=r if r2 is None else r2, depth=h)
    obj = _from_bm(name, bm, at, rot, color)
    if bevel:
        _bevel_mod(obj, bevel, 3)
        _bake(obj)
    flat(obj, 35)
    return obj


def cone(name: str, r1: float = 0.5, r2: float = 0.0, h: float = 1.0, at=(0, 0, 0), rot=(0, 0, 0),
         verts: int = 48, color=None):
    """Cone or frustum along Z: bottom radius r1, top radius r2."""
    return cylinder(name, r1, h, at, rot, verts, r2=r2, color=color)


def sphere(name: str, r: float = 0.5, at=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), segments: int = 48,
           color=None):
    """Sphere of radius r; scale=(sx, sy, sz) squashes it into an ellipsoid."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=max(8, segments // 2), radius=r)
    bmesh.ops.scale(bm, vec=Vector(scale), verts=bm.verts)
    obj = _from_bm(name, bm, at, rot, color)
    _smooth_shading(obj)
    return obj


def torus(name: str, R: float = 0.5, r: float = 0.1, at=(0, 0, 0), rot=(0, 0, 0), major: int = 48,
          minor: int = 16, scale=(1, 1, 1), color=None):
    """Ring lying flat (in XY) with ring radius R and tube radius r. rot=(90,0,0) stands it up facing front."""
    bm = bmesh.new()
    rings = []
    for i in range(major):
        a = 2 * math.pi * i / major
        ring = []
        for j in range(minor):
            b = 2 * math.pi * j / minor
            d = R + r * math.cos(b)
            ring.append(bm.verts.new((d * math.cos(a), d * math.sin(a), r * math.sin(b))))
        rings.append(ring)
    for i in range(major):
        for j in range(minor):
            a, b = rings[i], rings[(i + 1) % major]
            bm.faces.new((a[j], b[j], b[(j + 1) % minor], a[(j + 1) % minor]))
    bmesh.ops.scale(bm, vec=Vector(scale), verts=bm.verts)
    obj = _from_bm(name, bm, at, rot, color)
    _smooth_shading(obj)
    return obj


# --- shapes from profiles and outlines -------------------------------------------------------
def lathe(name: str, profile, at=(0, 0, 0), rot=(0, 0, 0), segments: int = 64, color=None, smooth: bool = True,
          smooth_: bool | None = None, cap: bool = True):
    """Spin a side profile around the Z axis (vases, bottles, cups, pawns, lamps).
    profile: [(radius, z), ...] from bottom to top. A radius of 0 closes that end; otherwise the ends
    are capped flat. Use profile(image) to read one from a picture."""
    pts = [(max(0.0, float(r)), float(z)) for r, z in profile]
    if len(pts) < 2:
        raise ValueError("lathe needs at least 2 profile points")
    bm = bmesh.new()
    rings = []
    for r, z in pts:
        if r < 1e-6:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * k / segments),
                                        r * math.sin(2 * math.pi * k / segments), z)) for k in range(segments)])
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            for k in range(segments):
                bm.faces.new((a[0], b[k], b[(k + 1) % segments]))
        elif len(b) == 1:
            for k in range(segments):
                bm.faces.new((a[k], b[0], a[(k + 1) % segments]))
        else:
            for k in range(segments):
                bm.faces.new((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k]))
    for ring in (rings[0], rings[-1]) if cap else ():   # flat caps on open ends (cap=False: an open shell)
        if len(ring) > 1:
            bm.faces.new(ring)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    obj = _from_bm(name, bm, at, rot, color)
    if (smooth if smooth_ is None else smooth_):     # smooth=False keeps flat facets (staves, low-poly)
        flat(obj, 40)
    return obj


_VIEW_AXES = {"front": (0, 2, 1), "back": (0, 2, 1), "right": (1, 2, 0), "left": (1, 2, 0), "top": (0, 1, 2)}


def extrude(name: str, outline_pts, depth: float = 0.1, at=(0, 0, 0), view: str = "front", rot=(0, 0, 0),
            bevel: float = 0.0, color=None):
    """Make a flat 2D outline into a solid slab (blades, logos, signs, keys, car sides, fins).
    outline_pts: [(u, v), ...] as seen from `view` (front: u=x, v=z; right: u=y, v=z; top: u=x, v=y).
    depth: thickness along the viewing direction, centred on at."""
    pts = [(float(u), float(v)) for u, v in outline_pts]
    if len(pts) > 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        raise ValueError("extrude needs at least 3 outline points")
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    if area < 0:
        pts.reverse()
    iu, iv, iw = _VIEW_AXES[view]
    bm = bmesh.new()

    def vert(u, v, w):
        c = [0.0, 0.0, 0.0]
        c[iu], c[iv], c[iw] = u, v, w
        return bm.verts.new(c)

    lo = [vert(u, v, -depth / 2) for u, v in pts]
    hi = [vert(u, v, depth / 2) for u, v in pts]
    bm.faces.new(lo)
    bm.faces.new(list(reversed(hi)))
    n = len(pts)
    for k in range(n):
        bm.faces.new((lo[k], lo[(k + 1) % n], hi[(k + 1) % n], hi[k]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    obj = _from_bm(name, bm, at, rot, color)
    if bevel:
        _bevel_mod(obj, bevel, 3)
        _bake(obj)
        flat(obj, 35)
    return obj


def tube(name: str, points, r: float = 0.03, at=(0, 0, 0), closed: bool = False, smooth_path: bool = True,
         color=None):
    """A round tube following 3D points (handles, pipes, cables, chair frames, lamp arms)."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 6
    cu.use_fill_caps = True
    sp = cu.splines.new("NURBS" if smooth_path and len(points) > 2 else "POLY")
    sp.points.add(len(points) - 1)
    for p, c in zip(sp.points, points):
        p.co = (*map(float, c), 1.0)
    sp.use_cyclic_u = closed
    if sp.type == "NURBS":
        sp.use_endpoint_u = not closed
        sp.order_u = min(4, len(points))
        sp.resolution_u = 16
    tmp = bpy.data.objects.new(name + "_curve", cu)
    bpy.context.scene.collection.objects.link(tmp)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp, do_unlink=True)
    bpy.data.curves.remove(cu)
    obj = _link(name, me)
    obj.location = Vector(at)
    if color is not None:
        color_(obj, color)
    _smooth_shading(obj)
    return obj


# --- reading pictures --------------------------------------------------------------------------
def _pixels(image: str, size: int = 384) -> np.ndarray:
    """The picture's RGBA pixels (row 0 at the BOTTOM), shrunk so the longer side is about `size`."""
    p = _path(image)
    if not p.is_file():
        raise FileNotFoundError(f"No image at {p}")
    img = bpy.data.images.load(str(p), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    px = px.reshape(h, w, 4)
    step = max(1, math.ceil(max(w, h) / size))
    return px[::step, ::step]


def _mask(image: str, size: int = 384) -> np.ndarray:
    """The object's silhouette in a picture, as a bool array with row 0 at the BOTTOM.
    Works with transparent PNGs, or a plain (roughly one-colour) background."""
    px = _pixels(image, size)
    a = px[..., 3]
    if a.min() < 0.5 and a.max() > 0.5 and (a < 0.5).mean() > 0.05:
        m = a > 0.5
    else:
        rgb = px[..., :3]
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        bg = np.median(border, axis=0)
        d = np.linalg.norm(rgb - bg, axis=2)
        spread = np.percentile(np.linalg.norm(border - bg, axis=1), 95)
        m = d > max(0.08, spread * 1.6)
    return _clean(m)


def _shift(m, dy, dx):
    out = np.zeros_like(m)
    h, w = m.shape
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = m[max(-dy, 0):h - max(dy, 0), max(-dx, 0):w - max(dx, 0)]
    return out


def _open(m):
    er = m & _shift(m, 1, 0) & _shift(m, -1, 0) & _shift(m, 0, 1) & _shift(m, 0, -1)
    return er | _shift(er, 1, 0) | _shift(er, -1, 0) | _shift(er, 0, 1) | _shift(er, 0, -1)


def _blobs(m: np.ndarray):
    """Connected blobs (4-neighbour) of a bool array: (labels array, sizes list). Label 0 = not in m."""
    h, w = m.shape
    lab = np.zeros(h * w, dtype=np.int32)
    flat = m.ravel()
    sizes = [0]
    for start in np.flatnonzero(flat):
        if lab[start]:
            continue
        n = len(sizes)
        lab[start] = n
        stack, count = [start], 0
        while stack:
            i = stack.pop()
            count += 1
            y, x = divmod(int(i), w)
            for j, ok in ((i - w, y > 0), (i + w, y < h - 1), (i - 1, x > 0), (i + 1, x < w - 1)):
                if ok and flat[j] and not lab[j]:
                    lab[j] = n
                    stack.append(j)
        sizes.append(count)
    return lab.reshape(h, w), sizes


def _clean(m: np.ndarray) -> np.ndarray:
    """Tidy a silhouette the same way for pictures and renders: drop specks and stray marks, fill tiny
    pinholes, but KEEP real gaps (between chair legs, inside a handle) so see-through parts count."""
    m = _open(m)
    if not m.any():
        return m
    lab, sizes = _blobs(m)
    big = max(sizes)
    keep = [k for k, n in enumerate(sizes) if k and n >= 0.02 * big]
    m = np.isin(lab, keep)
    area = int(m.sum())
    hl, hs = _blobs(~m)
    border = set(np.unique(np.concatenate([hl[0], hl[-1], hl[:, 0], hl[:, -1]])).tolist())
    small = [k for k, n in enumerate(hs) if k and k not in border and n < max(12, 0.004 * area)]
    if small:
        m = m | np.isin(hl, small)
    return m


def _fill_holes(m):
    """Fill every enclosed gap (a solid outline, for outline() and hulls)."""
    hl, _ = _blobs(~m)
    border = np.unique(np.concatenate([hl[0], hl[-1], hl[:, 0], hl[:, -1]]))
    return ~np.isin(hl, border[border > 0])


def _largest(m):
    """Keep the biggest connected blob."""
    if not m.any():
        return m
    lab, sizes = _blobs(m)
    return lab == int(np.argmax(sizes[1:])) + 1


def _trace(m: np.ndarray) -> list[tuple[float, float]]:
    """Outer boundary of a blob as (col, row) points, walking around it (Moore neighbour tracing)."""
    ys, xs = np.nonzero(m)
    i = np.lexsort((xs, ys))[0]
    start = (int(xs[i]), int(ys[i]))
    nb = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
    h, w = m.shape

    def on(x, y):
        return 0 <= x < w and 0 <= y < h and m[y, x]

    pts, cur, d = [start], start, 0
    for _ in range(8 * m.size):
        first = (d + 7) % 8 if d % 2 == 0 else (d + 6) % 8     # look from just right of the way we came
        for k in range(8):
            nd = (first + k) % 8
            nx, ny = cur[0] + nb[nd][0], cur[1] + nb[nd][1]
            if on(nx, ny):
                cur, d = (nx, ny), nd
                break
        else:
            break
        if cur == start:
            break
        pts.append(cur)
    return pts


def _rdp(a: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker on an open chain: which points to keep."""
    keep = np.zeros(len(a), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        p0, seg = a[lo], a[hi] - a[lo]
        L = math.hypot(*seg)
        sub = a[lo + 1:hi]
        d = (np.hypot(*(sub - p0).T) if L < 1e-9
             else np.abs(seg[0] * (sub[:, 1] - p0[1]) - seg[1] * (sub[:, 0] - p0[0])) / L)
        k = int(d.argmax())
        if d[k] > tol:
            keep[lo + 1 + k] = True
            stack += [(lo, lo + 1 + k), (lo + 1 + k, hi)]
    return keep


def _simplify(pts, tol):
    """Drop outline points that sit (within tol) on a straight line between their neighbours."""
    a = np.array(pts, dtype=float)
    if len(a) < 4:
        return [tuple(p) for p in a]
    far = int(np.hypot(*(a - a[0]).T).argmax())
    c1, c2 = a[:far + 1], np.vstack([a[far:], a[:1]])
    return [tuple(p) for p in c1[_rdp(c1, tol)]] + [tuple(p) for p in c2[_rdp(c2, tol)][1:-1]]


def outline(image: str, height: float | None = 1.0, width: float | None = None, detail: float = 0.004):
    """The silhouette of the object in a picture as [(u, v), ...] in metres, ready for extrude().
    Scaled so the object is `height` tall (or `width` wide), centred left-right, bottom at v=0.
    detail: smaller keeps more corners (fraction of the size)."""
    m = _largest(_fill_holes(_mask(image)))
    pts = _trace(m)
    ys, xs = np.nonzero(m)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    s = (width / (x1 - x0)) if width else (height / (y1 - y0))
    cx = (x0 + x1) / 2
    pts = [((x + 0.5 - cx) * s, (y + 0.5 - y0) * s) for x, y in pts]
    tol = detail * max((x1 - x0), (y1 - y0)) * s
    return [(round(u, 5), round(v, 5)) for u, v in _simplify(pts, tol)]


def profile(image: str, height: float = 1.0, samples: int = 60):
    """For a ROUND object seen from the side (vase, bottle, cup, pawn): its half-width at each height
    as [(radius, z), ...] from bottom to top, ready for lathe(). Scaled to `height` tall.
    Side parts (handles, nozzles, arms) get spun into rings: cut them off the picture's width by
    clamping those radii, and build those parts separately."""
    m = _fill_holes(_mask(image))
    ys = np.nonzero(m.any(axis=1))[0]
    y0, y1 = ys.min(), ys.max() + 1
    cols = np.nonzero(m.any(axis=0))[0]
    cx = (cols.min() + cols.max() + 1) / 2
    s = height / (y1 - y0)
    out = []
    for k in range(samples + 1):
        y = min(y1 - 1, int(y0 + (y1 - y0) * k / samples))
        row = np.nonzero(m[y])[0]
        r = 0.0 if not len(row) else max(cx - row.min(), row.max() + 1 - cx) * s
        z = (y + 0.5 - y0) * s if 0 < k < samples else (0 if k == 0 else height)
        out.append((round(float(r), 5), round(float(z), 5)))
    return out


def _slab(name: str, image: str, height: float, depth: float, view: str, gaps: bool = True):
    """The picture's silhouette made solid (scaled to `height`, centred, bottom at 0), with its
    see-through gaps cut out when gaps=True."""
    m = _mask(image)
    filled = _fill_holes(m)
    ys, xs = np.nonzero(filled)
    y0, x0, x1 = ys.min(), xs.min(), xs.max() + 1
    s = height / (ys.max() + 1 - y0)
    cx = (x0 + x1) / 2

    def poly(mask):
        pts = _trace(mask)
        return _simplify([((x + 0.5 - cx) * s, (y + 0.5 - y0) * s) for x, y in pts], 0.003 * height)

    obj = extrude(name, poly(_largest(filled)), depth, view=view)
    if gaps:
        hl, hs = _blobs(filled & ~m)
        for k, n in enumerate(hs):
            if k and n > max(12, 0.002 * filled.sum()):
                hp = poly(hl == k)
                if len(hp) >= 3:
                    cut(obj, extrude("_gap", hp, depth * 1.5, view=view))
    return obj


def hull_from_views(name: str, front: str | None = None, side: str | None = None, top: str | None = None,
                    height: float = 1.0, at=(0, 0, 0), color=None, gaps: bool = True):
    """Solid from 2 or 3 pictures of the same object (front, right side, top): each silhouette is
    extruded and the solids are intersected (the 'blueprint' method). gaps=True keeps what you can see
    through (between chair legs, under a stool seat), so open frames come out as frames."""
    big = height * 20
    pieces = []
    w_front = None
    if front:
        o = outline(front, height=height)
        w_front = max(u for u, _ in o) - min(u for u, _ in o)
        pieces.append(_slab(name + "_f", front, height, big, "front", gaps))
    if side:
        pieces.append(_slab(name + "_s", side, height, big, "right", gaps))
    if top:
        t = outline(top, width=w_front) if w_front else outline(top, height=height)
        ys = [v for _, v in t]
        mid = (max(ys) + min(ys)) / 2
        t = [(u, v - mid) for u, v in t]
        pieces.append(extrude(name + "_t", t, big, view="top", at=(0, 0, height / 2)))
    if len(pieces) < 2:
        raise ValueError("hull_from_views needs at least two of front / side / top")
    base = pieces[0]
    for p in pieces[1:]:
        intersect(base, p)
    base.name = name
    base.data.name = name
    base.location = Vector(at)
    if color is not None:
        color_(base, color)
    return base


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(max(0, min(1, v)) * 255 + 0.5):02x}" for v in rgb[:3])


def _runs(row: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) of each stretch of True in a row."""
    d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _colour_groups(cols: list, min_rows: int, tol: float = 0.16) -> list[tuple[int, int, np.ndarray]]:
    """Split a bottom-to-top list of row colours into stretches of one colour: [(first, last+1, rgb)]."""
    groups = []
    for i, c in enumerate(cols):
        if c is None:
            continue
        if groups and np.linalg.norm(groups[-1][2] - c) < tol and groups[-1][1] == i:
            g0, _, gc = groups[-1]
            groups[-1] = (g0, i + 1, (gc * (i - g0) + c) / (i - g0 + 1))
        else:
            groups.append((i, i + 1, np.array(c)))
    merged = []                                       # thin stripes join their neighbour
    for g in groups:
        if merged and (g[1] - g[0] < min_rows) and merged[-1][1] == g[0]:
            merged[-1] = (merged[-1][0], g[1], merged[-1][2])
        else:
            merged.append(g)
    if len(merged) > 1 and merged[0][1] - merged[0][0] < min_rows:
        merged[1] = (merged[0][0], merged[1][1], merged[1][2])
        merged.pop(0)
    return merged


def from_picture(name: str, image: str, height: float = 1.0, kind: str = "auto", depth: float | None = None,
                 side: str | None = None):
    """Build a whole model from ONE straight-on picture, in proper coloured parts.
    kind="round" (bottles, cones, vases, lamps, trophies): the body is spun from the picture and split into
    a part per colour band; side parts (handles, nozzles) become their own pieces, holes included.
    kind="flat" (signs, keys, logos, blades): the outline made solid, with each other colour as a raised piece.
    kind="frame" (needs side=): carved from the front and side pictures, see-through gaps kept (chairs,
    stools, signs on poles, cars), then split into a part per colour band.
    kind="auto" picks: with a side picture, round if it looks the same from the side, else frame; without
    one, round when the picture is left-right symmetric, else flat. Returns the list of parts made.
    Afterwards fix only what is still off (and replace pieces that should be another shape)."""
    px = _pixels(image)
    m = _mask(image)
    if not m.any():
        raise ValueError(f"Couldn't find an object in {image} (a plain background is needed)")
    filled = _fill_holes(m)
    ys, xs = np.nonzero(filled)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    s = height / (y1 - y0)
    cx = (x0 + x1) / 2
    if side and kind == "auto":
        sm = _fill_holes(_mask(side))
        sy, sx = np.nonzero(sm)
        sy0, sy1 = sy.min(), sy.max() + 1
        diffs = []                                    # does it look the same from the side? then it's round
        for i in range(20):
            f_row = filled[int(y0 + (i + 0.5) / 20 * (y1 - y0))]
            s_row = sm[int(sy0 + (i + 0.5) / 20 * (sy1 - sy0))]
            fw = f_row.sum() / (y1 - y0)
            sw = s_row.sum() / (sy1 - sy0)
            diffs.append(abs(fw - sw) / max(fw, sw, 1e-6))
        if (filled & ~m).sum() > 0.05 * filled.sum():
            kind = "frame"                           # see-through gaps: carve it from both views
        elif float(np.percentile(diffs, 80)) < 0.2:      # nozzles may differ on a few rows, not more
            kind = "round"
        else:
            kind = "frame"                           # different from the side (a sign on a pole, a car)
    if kind == "frame":
        if not side:
            raise ValueError('kind="frame" needs a side picture too: from_picture(..., side="pic-right.png")')
        hull = hull_from_views(name + "_hull", front=image, side=side, height=height)
        made, rgb = [], px[..., :3]
        cols = []
        for y in range(y0, y1):
            row = m[y]
            cols.append(np.median(rgb[y][row], axis=0) if row.sum() >= 2 else None)
        groups = _colour_groups(cols, max(2, (y1 - y0) // 30), tol=0.2)
        lo, hi = _bounds([hull])
        pad = 1.0 + (hi - lo).length
        for k, (g0, g1, col) in enumerate(groups):
            z0 = -1.0 if k == 0 else g0 * s
            z1 = height + 1 if k == len(groups) - 1 else g1 * s
            piece = duplicate(hull, f"{name}_{k}" if len(groups) > 1 else name)
            band = box("_band", (pad * 2, pad * 2, z1 - z0), at=((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, (z0 + z1) / 2))
            intersect(piece, band)
            if len(piece.data.polygons):
                color(piece, _hex(col))
                made.append(piece)
            else:
                delete(piece)
        delete(hull)
        return made
    if kind == "auto":
        flip = filled[:, ::-1]
        shift = int(round(2 * cx - filled.shape[1]))
        flip = _shift(flip, 0, shift)
        sym = (filled & flip).sum() / max((filled | flip).sum(), 1)
        kind = "round" if sym >= 0.9 else "flat"
    made = []
    rgb = px[..., :3]
    if kind == "flat":
        d = depth or round(0.04 * max(height, (x1 - x0) * s), 4)
        base_col = np.median(rgb[m], axis=0)
        made.append(extrude(name, outline(image, height=height), d, color=_hex(base_col)))
        # other colours: raised pieces
        far = np.linalg.norm(rgb - base_col, axis=2) > 0.2
        lab, sizes = _blobs(m & far)
        for k, n in enumerate(sizes):
            if not k or n < 0.01 * m.sum():
                continue
            blob = lab == k
            pts = _trace(_fill_holes(blob))
            if len(pts) < 3:
                continue
            pts = _simplify([((x + 0.5 - cx) * s, (y + 0.5 - y0) * s) for x, y in pts], 0.004 * height)
            if len(pts) >= 3:
                made.append(extrude(f"{name}_{len(made)}", pts, d * 1.2,
                                    color=_hex(np.median(rgb[blob], axis=0))))
        return made
    # round: the body from the run through the middle of each row. Where a handle joins the body, that
    # run is too wide: rows through the handle's hole show the body's true width, and the rows around
    # them are smoothed across.
    def mid_r(row):
        mid = [(a, b) for a, b in _runs(row) if a <= cx < b]
        return max(cx - mid[0][0], mid[0][1] - cx) if mid else None

    n = y1 - y0
    r_full = [mid_r(filled[y]) for y in range(y0, y1)]
    r_open = [mid_r(m[y]) for y in range(y0, y1)]
    gap = [rf is not None and ro is not None and rf - ro > 2 for rf, ro in zip(r_full, r_open)]
    strokes = [b - a for i, y in enumerate(range(y0, y1)) if gap[i]
               for a, b in _runs(m[y]) if not (a <= cx < b)]
    reach = 2 * int(np.median(strokes)) + 3 if strokes else 0      # a handle joins over about 2 strokes
    zone = [any(gap[max(0, i - reach):i + reach + 1]) for i in range(n)]
    est = np.array([np.nan if r is None else r for r in r_full], dtype=float)
    for i in range(n):
        if zone[i]:
            est[i] = r_open[i] if gap[i] else np.nan
    if side:                                         # round body = what shows in BOTH views; the rest is side parts
        sm = _fill_holes(_mask(side))
        sys_, sxs = np.nonzero(sm)
        sy0, sy1 = sys_.min(), sys_.max() + 1
        scx = (sxs.min() + sxs.max() + 1) / 2
        k_side = (height / (sy1 - sy0)) / s           # side pixels -> front pixels
        for i in range(n):
            row = sm[min(sy1 - 1, int(sy0 + (i + 0.5) / n * (sy1 - sy0)))]
            mid = [(a, b) for a, b in _runs(row) if a <= scx < b]
            if mid and not np.isnan(est[i]):
                est[i] = min(est[i], max(scx - mid[0][0], mid[0][1] - scx) * k_side)
    good = ~np.isnan(est)
    if good.any() and (~good).any():
        idx = np.arange(n)
        fill_in = np.interp(idx, idx[good], est[good])
        gi = idx[good]
        for i in idx[~good]:                          # past the last known row: carry the slope on, not flat
            side_ = gi[gi < i] if i > gi.max() else gi[gi > i] if i < gi.min() else None
            if side_ is not None and len(side_) >= 3:
                near = side_[-8:] if i > gi.max() else side_[:8]
                a_, b_ = np.polyfit(near, est[near], 1)
                fill_in[i] = max(0.0, a_ * i + b_)
        est = np.where(good | np.array(zone), np.where(good, est, fill_in), est)
    body = np.zeros_like(filled)
    radius, cols = [], []
    for i, y in enumerate(range(y0, y1)):
        r = est[i]
        if np.isnan(r) or r <= 0:
            radius.append(0.0)
            cols.append(None)
            continue
        body[y, max(0, int(round(cx - r))):int(round(cx + r))] = True
        radius.append(float(r) * s)
        inner = slice(int(cx - 0.35 * r), int(cx + 0.35 * r) + 1)
        cols.append(np.median(rgb[y, inner], axis=0))
    groups = _colour_groups(cols, max(2, (y1 - y0) // 40))
    rad = np.array(radius)
    smooth_r = rad.copy()                             # pixel noise makes ridges: median of 5 rows, steps kept
    for i in range(len(rad)):
        win = rad[max(0, i - 2):i + 3]
        smooth_r[i] = float(np.median(win[win > 0])) if (win > 0).any() and rad[i] > 0 else 0.0
    for k, (g0, g1, col) in enumerate(groups):
        chain = np.array([(smooth_r[i], (i + 0.5) * s) for i in range(g0, g1)])
        if len(chain) > 2:
            chain = chain[_rdp(chain, 0.6 * s)]       # straight where the picture is straight
        prof = [(float(r), float(z)) for r, z in chain]
        prof = [(0.0, g0 * s), (prof[0][0], g0 * s)] + prof + [(prof[-1][0], g1 * s), (0.0, g1 * s)]
        made.append(lathe(f"{name}_{k}" if len(groups) > 1 else name, prof, color=_hex(col)))
    # side parts: what the spun body doesn't cover
    grown = body | _shift(body, 0, 1) | _shift(body, 0, -1) | _shift(body, 0, 2) | _shift(body, 0, -2)
    side = _open(m & ~grown)                          # the real picture, so handle holes stay open
    lab, sizes = _blobs(side)
    for k, n in enumerate(sizes):
        if not k or n < 0.004 * filled.sum():
            continue
        blob = lab == k
        solid = _fill_holes(blob)
        rw = [b - a for y in range(blob.shape[0]) for a, b in _runs(blob[y])]
        cw = [b - a for x in range(blob.shape[1]) for a, b in _runs(blob[:, x])]
        stroke = min(float(np.median(rw)), float(np.median(cw)))     # a bar's thickness, not its length
        thick = depth or max(2.0, stroke) * s
        pts = _trace(solid)
        pts = _simplify([((x + 0.5 - cx) * s, (y + 0.5 - y0) * s) for x, y in pts], 0.003 * height)
        if len(pts) < 3:
            continue
        piece = extrude(f"{name}_side{len(made)}", pts, thick, color=_hex(np.median(rgb[blob], axis=0)))
        hl, hs = _blobs(solid & ~blob)                 # the hole in a handle
        for j, hn in enumerate(hs):
            if j and hn > 8:
                hp = _trace(hl == j)
                hp = _simplify([((x + 0.5 - cx) * s, (y + 0.5 - y0) * s) for x, y in hp], 0.003 * height)
                if len(hp) >= 3:
                    cut(piece, extrude("_hole", hp, thick * 3))
        made.append(piece)
    return made


# --- modifiers and edits -------------------------------------------------------------------------
def _bevel_mod(obj, width, segments):
    m = obj.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segments
    m.limit_method = "ANGLE"
    m.harden_normals = True          # flat faces stay flat next to the rounded edge
    return m


def bevel(o, width: float = 0.02, segments: int = 3):
    """Round off sharp edges (real objects never have razor edges)."""
    obj = _obj(o)
    _bevel_mod(obj, width, segments)
    _bake(obj)
    flat(obj, 35)
    return obj


def _smooth_shading(obj):
    try:
        obj.data.shade_smooth()
    except AttributeError:
        obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))


def flat(o, angle: float = 30):
    """Smooth shading on curved faces, crisp edges where faces meet at more than `angle` degrees."""
    obj = _obj(o)
    _smooth_shading(obj)
    try:
        obj.data.set_sharp_from_angle(angle=math.radians(angle))
    except (AttributeError, TypeError):
        pass
    return obj


def smooth(o, levels: int = 2):
    """Subdivide and smooth (organic, soft shapes). Boxy inputs become rounded."""
    obj = _obj(o)
    m = obj.modifiers.new("Smooth", "SUBSURF")
    m.levels = m.render_levels = levels
    _smooth_shading(obj)
    return obj


def mirror(o, axis: str = "x"):
    """Mirror a part across the model's centre line (x = 0 for "x"): build the left part where it really
    goes, get the right one for free."""
    obj = apply(_obj(o))          # mirror around the world centre, not the part's own middle
    m = obj.modifiers.new("Mirror", "MIRROR")
    m.use_axis = ["x" in axis, "y" in axis, "z" in axis]
    m.use_clip = True
    m.mirror_object = None
    return obj


def array(o, count: int, offset=(1, 0, 0)):
    """count copies, each moved by offset (metres) from the last: shelves, fence posts, steps, planks."""
    obj = _obj(o)
    m = obj.modifiers.new("Array", "ARRAY")
    m.count = count
    m.use_relative_offset = False
    m.use_constant_offset = True
    try:
        m.constant_offset_displace = offset          # Blender 5
    except AttributeError:
        m.constant_offset_displacement = offset      # older Blender
    return obj


def radial(o, count: int, axis: str = "z", center=(0, 0, 0)):
    """count copies spread evenly around the axis through center (fins, spokes, petals, chair legs)."""
    obj = _obj(o)
    apply(obj)
    made = [obj]
    for k in range(1, count):
        c = duplicate(obj, f"{obj.name}.{k}")
        ang = 2 * math.pi * k / count
        R = Matrix.Rotation(ang, 4, axis.upper())
        T = Matrix.Translation(Vector(center))
        c.matrix_world = T @ R @ T.inverted() @ obj.matrix_world
        made.append(c)
    return join(made, obj.name)


def solidify(o, thickness: float = 0.01):
    """Give a thin surface real thickness (a cup wall, a lampshade, a bowl)."""
    obj = _obj(o)
    m = obj.modifiers.new("Solidify", "SOLIDIFY")
    m.thickness = thickness
    m.offset = -1
    return obj


def _boolean(a, b, op, keep):
    a, b = _obj(a), _obj(b)
    apply(b)
    m = a.modifiers.new("Bool", "BOOLEAN")
    m.operation = op
    m.object = b
    m.solver = "EXACT"
    apply(a)
    if not keep:
        bpy.data.objects.remove(b, do_unlink=True)
    else:
        b.hide_render = b.hide_viewport = False
    return a


def cut(a, b, keep: bool = False):
    """Cut shape b out of a (holes, windows, hollows, grooves). b is removed unless keep=True."""
    return _boolean(a, b, "DIFFERENCE", keep)


def union(a, b, keep: bool = False):
    """Merge b into a as one solid."""
    return _boolean(a, b, "UNION", keep)


def intersect(a, b, keep: bool = False):
    """Keep only where a and b overlap."""
    return _boolean(a, b, "INTERSECT", keep)


def join(objs, name: str | None = None):
    """Join parts into one object (keeps each part's colour)."""
    objs = [_obj(o) for o in objs]
    for o in objs:
        apply(o)
    base = objs[0]
    bm = bmesh.new()
    mats = []
    for o in objs:
        me = o.data.copy()          # apply() already baked its place into the mesh (matrix_world can be stale)
        offset = len(mats)
        for mat in o.data.materials:
            mats.append(mat)
        for p in me.polygons:
            p.material_index += offset
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    out = bpy.data.meshes.new(name or base.name)
    bm.to_mesh(out)
    bm.free()
    for mat in mats:
        out.materials.append(mat)
    keep_name = name or base.name
    for o in objs:
        bpy.data.objects.remove(o, do_unlink=True)
    obj = _link(keep_name, out)
    _smooth_shading(obj) if any(p.use_smooth for p in out.polygons) else None
    return obj


def apply(o):
    """Bake a part's modifiers and its move/turn/scale into the mesh itself."""
    obj = _obj(o)
    if obj.modifiers:
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
        old = obj.data
        obj.modifiers.clear()
        obj.data = me
        if old.users == 0:
            bpy.data.meshes.remove(old)
    if obj.parent is None:
        obj.data.transform(obj.matrix_basis)
        obj.matrix_basis = Matrix.Identity(4)
    return obj


def duplicate(o, name: str, at=None):
    obj = _obj(o)
    c = obj.copy()
    c.data = obj.data.copy()
    c.name = name
    bpy.context.scene.collection.objects.link(c)
    if at is not None:
        c.location = Vector(at)
    return c


def move(o, at):
    obj = _obj(o)
    obj.location = Vector(at)
    return obj


def rotate(o, rot):
    """rot in degrees (x, y, z)."""
    obj = _obj(o)
    obj.rotation_euler = Euler([math.radians(a) for a in rot])
    return obj


def scale(o, s):
    obj = _obj(o)
    obj.scale = Vector(s) if hasattr(s, "__len__") else Vector((s, s, s))
    return obj


# --- colour ------------------------------------------------------------------------------------
def _rgba(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        c = tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    c = tuple(float(x) for x in c)
    return c + (1.0,) if len(c) == 3 else c


def _linear(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def color(o, c="#cccccc", rough: float = 0.5, metal: float = 0.0, name: str | None = None):
    """Paint a part: c is '#rrggbb' or (r, g, b) 0-1. rough 0 = glossy, 1 = matte; metal 0/1."""
    obj = _obj(o)
    r, g, b, a = _rgba(c)
    key = name or f"{obj.name}_mat"
    mat = bpy.data.materials.get(key) or bpy.data.materials.new(key)
    lin = (_linear(r), _linear(g), _linear(b), a)
    mat.diffuse_color = lin                     # what the preview shows
    mat.roughness = rough
    mat.metallic = 0.25 * metal                 # preview only: full metal looks black there (exports use the node)
    try:
        nt = mat.node_tree
        if nt is None:
            mat.use_nodes = True
            nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = lin
            bsdf.inputs["Roughness"].default_value = rough
            bsdf.inputs["Metallic"].default_value = metal
    except Exception:
        pass
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


color_ = color          # inside functions that take a `color` argument


# --- placing and finishing ----------------------------------------------------------------------
def _bounds(objs=None):
    objs = objs or [o for o in parts() if not o.hide_render]
    if not objs:
        return Vector((0, 0, 0)), Vector((0, 0, 0))
    dg = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        ev = o.evaluated_get(dg)
        for c in ev.bound_box:
            w = ev.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    return lo, hi


def size_of(o=None):
    """(x, y, z) size in metres of one part, or of the whole model."""
    lo, hi = _bounds([_obj(o)] if o is not None else None)
    return tuple(round(v, 4) for v in (hi - lo))


def ground():
    """Move the whole model so it stands on z = 0, centred on x and y."""
    lo, hi = _bounds()
    d = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    for o in parts():
        if o.parent is None:
            o.location -= d


def top_of(o) -> float:
    """Height (z) of a part's highest point."""
    return round(_bounds([_obj(o)])[1].z, 5)


def bottom_of(o) -> float:
    """Height (z) of a part's lowest point."""
    return round(_bounds([_obj(o)])[0].z, 5)


def on_top(part, of=None, gap: float = 0.0, sink: float = 0.0):
    """Move `part` up or down so it sits exactly on top of `of` (or on the floor if of is None).
    x and y stay. sink pushes it slightly into the part below (hides seams). No height maths needed."""
    obj = _obj(part)
    base = 0.0 if of is None else top_of(of)
    obj.location.z += base + gap - sink - bottom_of(obj)
    bpy.context.view_layer.update()
    return obj


def stack(parts_bottom_to_top, sink: float = 0.0):
    """Stack parts in order, each sitting on the one before; the first stands on the floor.
    stack(["base", "body", "band", "tip"]): build each at any height, this puts them right."""
    prev = None
    for o in parts_bottom_to_top:
        on_top(o, prev, sink=sink if prev is not None else 0.0)
        prev = o
    return _obj(prev) if prev is not None else None


def fit(height: float | None = None, width: float | None = None):
    """Scale the WHOLE model evenly so it is exactly `height` tall (or `width` wide), standing on the floor."""
    lo, hi = _bounds()
    ext = hi - lo
    k = (height / ext.z) if height else (width / ext.x) if width else 1.0
    for o in parts():
        if o.parent is None:
            apply(o)
            o.data.transform(Matrix.Scale(k, 4))
    bpy.context.view_layer.update()
    ground()


def _floating() -> list[str]:
    """Parts that touch nothing: not the floor, not any other part (a sign of wrong positions)."""
    ps = [o for o in parts() if not o.hide_render]
    if len(ps) < 2:
        return []
    boxes = {o.name: _bounds([o]) for o in ps}
    floor = min(lo.z for lo, _ in boxes.values())
    tol = 0.002 + 0.002 * max((hi - lo).length for lo, hi in boxes.values())

    def meet(a, b, axes=3):
        return all(a[0][i] <= b[1][i] + tol and b[0][i] <= a[1][i] + tol for i in range(axes))

    out = []
    for n, box_ in boxes.items():
        if box_[0].z <= floor + tol or any(meet(box_, b) for m, b in boxes.items() if m != n):
            continue
        below = [b[1].z for m, b in boxes.items() if m != n and b[1].z <= box_[0].z + tol and meet(box_, b, 2)]
        gap = f" ({box_[0].z - max(below):.3f} m above the part under it)" if below else ""
        out.append(f"{n} floats: it touches no other part{gap}. Use on_top({n!r}, <part below>) or stack([...]).")
    return out


def save(path: str) -> str:
    q = _path(path, write=True)
    q.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(q), check_existing=False)
    return str(q)


def export(path: str) -> str:
    """Export for games / other apps: .glb .gltf .fbx .obj .stl (by extension)."""
    q = _path(path, write=True)
    q.parent.mkdir(parents=True, exist_ok=True)
    ext = q.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.export_scene.gltf(filepath=str(q), export_format="GLB" if ext == ".glb" else "GLTF_SEPARATE",
                                  export_apply=True)
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(filepath=str(q), use_mesh_modifiers=True)
    elif ext == ".obj":
        bpy.ops.wm.obj_export(filepath=str(q), apply_modifiers=True)
    elif ext == ".stl":
        bpy.ops.wm.stl_export(filepath=str(q), apply_modifiers=True)
    else:
        raise ValueError("export to .glb, .gltf, .fbx, .obj or .stl")
    print(f"Exported {q}")
    return str(q)


def report() -> str:
    """What's in the scene: every part with its size, position, faces and colour."""
    dg = bpy.context.evaluated_depsgraph_get()
    lines = []
    for o in sorted(parts(), key=lambda o: o.name):
        ev = o.evaluated_get(dg)
        mats = ", ".join(m.name for m in o.data.materials if m) or "no colour"
        lo, hi = _bounds([o])
        lines.append(f"- {o.name}: size {tuple(round(v, 3) for v in hi - lo)} at "
                     f"{tuple(round(v, 3) for v in (lo + hi) / 2)}, {len(ev.data.polygons):,} faces, {mats}")
    lo, hi = _bounds()
    head = f"{len(lines)} part(s). Whole model: {tuple(round(v, 3) for v in hi - lo)} m (x wide, y deep, z tall)."
    warn = _floating()
    tail = ("\nWARNING:\n" + "\n".join("- " + w for w in warn)) if warn else ""
    return head + ("\n" + "\n".join(lines) if lines else "") + tail


# --- looking: previews and comparing with a picture (used by Xyro's tools) -------------------------
def _camera(view: str, lo: Vector, hi: Vector, aspect: float = 1.0):
    sc = bpy.context.scene
    cam = sc.camera
    if cam is None or cam.name != "_xb_cam":
        cam = bpy.data.objects.new("_xb_cam", bpy.data.cameras.new("_xb_cam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
    c = (lo + hi) / 2
    ext = hi - lo
    D = max(ext.length, 0.01) * 3 + 1
    cam.data.clip_end = D * 4
    cam.data.clip_start = 0.001
    if view == "persp":
        cam.data.type = "PERSP"
        cam.data.lens = 50
        az, el = math.radians(35), math.radians(22)
        d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
        r = max(ext.length / 2, 0.005)
        dist = r / math.sin(math.atan(18 / 50)) * 1.08
        cam.location = c + d * dist
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        return cam
    cam.data.type = "ORTHO"
    if view in ("front", "back"):
        w, h = ext.x, ext.z
        cam.location = c + Vector((0, -D if view == "front" else D, 0))
        cam.rotation_euler = (math.radians(90), 0, 0 if view == "front" else math.radians(180))
    elif view in ("right", "left"):
        w, h = ext.y, ext.z
        cam.location = c + Vector((D if view == "right" else -D, 0, 0))
        cam.rotation_euler = (math.radians(90), 0, math.radians(90 if view == "right" else -90))
    else:
        w, h = ext.x, ext.y
        cam.location = c + Vector((0, 0, D))
        cam.rotation_euler = (0, 0, 0)
    cam.data.ortho_scale = max(w, h * aspect, 0.001) * 1.12
    return cam


def _render(path: Path, view: str, size: int = 512, solid_black: bool = False):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "SINGLE" if solid_black else "MATERIAL"
    sh.single_color = (0.6, 0.6, 0.6)
    sh.show_object_outline = not solid_black
    sh.show_cavity = not solid_black
    sh.show_shadows = False
    try:
        sc.display_settings.view_transform = "Standard"
    except Exception:
        pass
    lo, hi = _bounds()
    _camera(view, lo, hi)
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return _load_rgba(path)


def _load_rgba(path: Path) -> np.ndarray:
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)


def _save_rgba(arr: np.ndarray, path: Path) -> None:
    h, w = arr.shape[:2]
    img = bpy.data.images.new("_xb_out", w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(arr, dtype=np.float32).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def _on(bg, rgba):
    a = rgba[..., 3:4]
    out = bg.copy()
    out[..., :3] = rgba[..., :3] * a + bg[..., :3] * (1 - a)
    return out


# A tiny 5x7 font for panel labels (rows top to bottom).
_FONT = {
    "A": "01110100011000111111100011000110001", "B": "11110100011000111110100011000111110",
    "C": "01110100011000010000100001000101110", "D": "11110100011000110001100011000111110",
    "E": "11111100001000011110100001000011111", "F": "11111100001000011110100001000010000",
    "G": "01110100011000010111100011000101111", "H": "10001100011000111111100011000110001",
    "I": "01110001000010000100001000010001110", "K": "10001100101010011000101001001010001",
    "L": "10000100001000010000100001000011111", "M": "10001110111010110101100011000110001",
    "N": "10001110011010110011100011000110001", "O": "01110100011000110001100011000101110",
    "P": "11110100011000111110100001000010000", "R": "11110100011000111110101001001010001",
    "S": "01111100001000001110000010000111110", "T": "11111001000010000100001000010000100",
    "U": "10001100011000110001100011000101110", "W": "10001100011000110101101011101110001",
    "Y": "10001100010101000100001000010000100", "3": "11110000010000101110000010000111110",
    "4": "00010001100101010010111110001000010", "/": "00001000010001000100010001000010000",
    " ": "0" * 35, "-": "00000000000000011111000000000000000", ".": "00000000000000000000000000110001100",
    "0": "01110100011001110101110011000101110", "1": "00100011000010000100001000010001110",
    "2": "01110100010000100010001000100011111", "5": "11111100001111000001000011000101110",
    "6": "01110100001000011110100011000101110", "7": "11111000010001000100010000100001000",
    "8": "01110100011000101110100011000101110", "9": "01110100011000101111000010000101110",
    "%": "11001110010001000100010001001110011", ":": "00000011000110000000011000110000000",
    "X": "10001100010101000100010101000110001", "J": "00111000100001000010000101001001100",
    "Q": "01110100011000110001101011001001101", "V": "10001100011000110001100010101000100",
    "Z": "11111000010001000100010001000011111",
}


def _label(arr, text, x, y, scale=3, col=(0.15, 0.15, 0.15)):
    """Write text with its top-left corner at (x, y) from the TOP of the image."""
    h = arr.shape[0]
    for ch in text.upper():
        bits = _FONT.get(ch, _FONT[" "])
        for r in range(7):
            for c in range(5):
                if bits[r * 5 + c] == "1":
                    y0 = h - (y + (r + 1) * scale)
                    arr[y0:y0 + scale, x + c * scale:x + (c + 1) * scale, :3] = col
        x += 6 * scale


VIEW_LABELS = {"front": "FRONT", "back": "BACK", "right": "RIGHT", "left": "LEFT", "top": "TOP", "persp": "3/4"}


def _preview(out: str, views=("front", "right", "top", "persp")) -> str:
    """Four views in one picture (default FRONT, RIGHT / TOP, 3/4)."""
    views = [v for v in views if v in VIEW_LABELS][:4] or ["front", "right", "top", "persp"]
    while len(views) < 4:
        views.append("persp")
    out_p = Path(out)
    tmp = out_p.with_suffix(".tmp.png")
    S = 512
    sheet = np.ones((2 * S, 2 * S, 4), dtype=np.float32)
    sheet[..., :3] = 0.93
    if not parts():
        _label(sheet, "EMPTY SCENE", 20, 20, 5)
        _save_rgba(sheet, out_p)
        return str(out_p)
    for k, view in enumerate(views):
        lab = VIEW_LABELS[view]
        rgba = _render(tmp, view, S)
        bg = np.ones((S, S, 4), dtype=np.float32)
        bg[..., :3] = 0.93 if k % 3 == 0 else 0.89
        tile = _on(bg, rgba)
        _label(tile, lab, 12, 12, 3)
        row, col = 1 - k // 2, k % 2         # row 1 = top of the picture (numpy row 0 is the bottom)
        sheet[row * S:(row + 1) * S, col * S:(col + 1) * S] = tile
    lo, hi = _bounds()
    e = hi - lo
    _label(sheet, f"{e.x:.2f} X {e.y:.2f} X {e.z:.2f} M", S + 12, 2 * S - 30, 3, (0.35, 0.35, 0.35))
    tmp.unlink(missing_ok=True)
    _save_rgba(sheet, out_p)
    return str(out_p)


def _fit(mask: np.ndarray, size: int, box: int):
    """Crop to the silhouette and scale it so its HEIGHT is `box` px, bottom-centred in a size x size
    canvas (row 0 = bottom). Returns the canvas and the scale used."""
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return np.zeros((size, size), bool), 1.0
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ch, cw = crop.shape
    s = box / ch
    nh, nw = max(1, round(ch * s)), max(1, round(cw * s))
    ri = np.minimum((np.arange(nh) / s).astype(int), ch - 1)
    ci = np.minimum((np.arange(nw) / s).astype(int), cw - 1)
    small = crop[ri][:, ci]
    canvas = np.zeros((size, size), bool)
    y0 = (size - box) // 2
    x0 = (size - nw) // 2
    xa, xb_ = max(0, x0), min(size, x0 + nw)
    canvas[y0:y0 + nh, xa:xb_] = small[:, xa - x0:xb_ - x0]
    return canvas, s


def _fit_rgb(rgba: np.ndarray, mask: np.ndarray, size: int, box: int):
    ys, xs = np.nonzero(mask)
    out = np.ones((size, size, 4), dtype=np.float32)
    if not len(ys):
        return out
    crop = rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ch, cw = crop.shape[:2]
    s = box / ch
    nh, nw = max(1, round(ch * s)), max(1, round(cw * s))
    ri = np.minimum((np.arange(nh) / s).astype(int), ch - 1)
    ci = np.minimum((np.arange(nw) / s).astype(int), cw - 1)
    small = crop[ri][:, ci]
    y0 = (size - box) // 2
    x0 = (size - nw) // 2
    xa, xb_ = max(0, x0), min(size, x0 + nw)
    out[y0:y0 + nh, xa:xb_] = small[:, xa - x0:xb_ - x0]
    out[..., 3] = 1
    return out


def _compare(reference: str, view: str, out: str) -> dict:
    """Render the model from `view`, line its silhouette up with the picture's (same height, centred)
    and score the overlap. Writes a 3-panel picture: REFERENCE | YOURS | DIFF."""
    S, BOX = 384, 300
    out_p = Path(out)
    tmp = out_p.with_suffix(".tmp.png")
    ref_mask = _mask(reference, S)
    if not parts():
        return {"error": "The scene is empty: build the model first."}
    model_rgba = _render(tmp, view, 512)
    model_mask = _clean(model_rgba[..., 3] > 0.5)
    tmp.unlink(missing_ok=True)
    if not model_mask.any():
        return {"error": f"Nothing visible from the {view} view."}
    if not ref_mask.any():
        return {"error": "Couldn't find the object in the reference picture (it needs a plain background)."}
    def wh(m):
        ys, xs = np.nonzero(m)
        return (xs.max() - xs.min() + 1) / (ys.max() - ys.min() + 1)

    ar_ref, ar_mod = wh(ref_mask), wh(model_mask)
    BOX = int(min(BOX, BOX / max(ar_ref, ar_mod, 1e-6)))     # both the same height; the wider one still fits
    A, _ = _fit(ref_mask, S, BOX)
    B, _ = _fit(model_mask, S, BOX)

    def overlap(b):
        return float((A & b).sum() / max((A | b).sum(), 1))

    best = max(((dy, dx) for dy in range(-3, 4) for dx in range(-3, 4)),
               key=lambda d: overlap(_shift(B, *d)))          # forgive pixel rounding when lining up
    B = _shift(B, *best)
    iou = round(overlap(B), 3)
    notes = []
    ratio = ar_mod / ar_ref
    if ratio > 1.06:
        notes.append(f"Proportions: yours is {round((ratio - 1) * 100)}% too WIDE for its height "
                     f"(width/height {ar_mod:.2f}, picture {ar_ref:.2f}).")
    elif ratio < 0.94:
        notes.append(f"Proportions: yours is {round((1 / ratio - 1) * 100)}% too NARROW for its height "
                     f"(width/height {ar_mod:.2f}, picture {ar_ref:.2f}).")
    # width at several heights: the most useful fix list for most objects
    y0 = (S - BOX) // 2
    rows = []
    for pct in (5, 20, 35, 50, 65, 80, 95):
        y = y0 + int(BOX * pct / 100)
        def width(M, yy):
            r = np.nonzero(M[yy])[0]
            return (r.max() - r.min() + 1) / BOX if len(r) else 0.0

        def off(wa, wb):
            return (wa > 0.02 and abs(wb - wa) / wa > 0.15 and abs(wb - wa) > 0.015) or (wa == 0 < wb) or (wb == 0 < wa)

        near = range(max(0, y - 4), min(S, y + 5))
        pairs = [(width(A, yy), width(B, yy)) for yy in near]
        wa, wb = (float(np.median([p_[0] for p_ in pairs])), float(np.median([p_[1] for p_ in pairs])))
        rows.append((pct, wa, wb))
        bad = [p_ for p_ in pairs if off(*p_)]
        if len(bad) >= 0.7 * len(pairs):     # only when it holds on most nearby rows (not just an edge)
            wa, wb = float(np.median([p_[0] for p_ in bad])), float(np.median([p_[1] for p_ in bad]))
            what = "too wide" if wb > wa else "too narrow" if wb > wa * 0.4 else "much too thin" if wb > 0 else "missing"
            if wa == 0:
                what = "shape where the picture has none"
            notes.append(f"At {pct}% of the height: yours is {what} "
                         f"(width {wb:.2f} vs picture {wa:.2f}, as a fraction of the height).")
    # regions
    names_v = ["bottom", "middle", "top"]
    names_h = ["left", "centre", "right"]
    cols = np.nonzero((A | B).any(axis=0))[0]
    xl, xr = int(cols.min()), int(cols.max()) + 1
    for i in range(3):
        for j in range(3):
            ys = slice(y0 + BOX * i // 3, y0 + BOX * (i + 1) // 3)
            xs = slice(xl + (xr - xl) * j // 3, xl + (xr - xl) * (j + 1) // 3)
            a, b = A[ys, xs], B[ys, xs]
            ref_n = max(a.sum(), BOX * BOX // 90)
            miss = (a & ~b).sum() / ref_n
            extra = (b & ~a).sum() / ref_n
            if miss > 0.15:
                notes.append(f"{names_v[i]}-{names_h[j]}: shape MISSING there ({round(miss * 100)}% of the picture's "
                             f"shape in that area) - add or extend a part.")
            if extra > 0.15:
                notes.append(f"{names_v[i]}-{names_h[j]}: EXTRA shape there ({round(extra * 100)}%) - trim or shrink.")
    # the picture
    ref_rgba = _load_rgba(_path(reference))
    step = max(1, math.ceil(max(ref_rgba.shape[:2]) / S))
    ref_small = ref_rgba[::step, ::step]
    ref_small = ref_small[:ref_mask.shape[0], :ref_mask.shape[1]]
    ref_small = ref_small.copy()
    ref_small[~ref_mask] = (1, 1, 1, 1)                # the picture's background shown white, like the others
    panel_ref = _fit_rgb(ref_small, ref_mask, S, BOX)
    white = np.ones_like(model_rgba)
    panel_mod = _fit_rgb(_on(white, model_rgba), model_mask, S, BOX)
    diff = np.ones((S, S, 4), dtype=np.float32)
    diff[A & B, :3] = (0.62, 0.62, 0.62)              # (B is already shifted to line up)
    diff[A & ~B, :3] = (0.9, 0.15, 0.15)
    diff[B & ~A, :3] = (0.15, 0.35, 0.95)
    sheet = np.ones((S + 80, 3 * S + 20, 4), dtype=np.float32)
    sheet[..., :3] = 0.85
    for k, pnl in enumerate((panel_ref, panel_mod, diff)):
        sheet[40:S + 40, k * (S + 10):k * (S + 10) + S] = pnl
    for k, lab in enumerate(("REFERENCE", "YOURS", "DIFF: RED MISSING BLUE EXTRA")):
        _label(sheet, lab, k * (S + 10) + 8, 12, 2)
    _label(sheet, f"MATCH {round(iou * 100)}%   VIEW {view.upper()}", 8, S + 50, 3)    # same number as the text
    _save_rgba(sheet, out_p)
    cols_a = np.nonzero(A.any(axis=0))[0]
    mid = (cols_a.min() + cols_a.max()) / 2
    flipped = np.zeros_like(A)                      # the picture mirrored about its own middle
    src = np.arange(S)
    dst = np.round(2 * mid - src).astype(int)
    ok = (dst >= 0) & (dst < S)
    flipped[:, dst[ok]] = A[:, src[ok]]
    symmetric = float((A & flipped).sum() / max((A | flipped).sum(), 1))
    lo, hi = _bounds()
    return {"score": round(iou, 3), "view": view, "notes": notes, "symmetric": round(symmetric, 3),
            "model_size": [round(v, 4) for v in hi - lo],
            "widths": [{"height_pct": p, "picture": round(a, 3), "yours": round(b, 3)} for p, a, b in rows]}


# --- forgiving names: small models often write position= / colour= / rotation= ------------------
_ALIASES = {"position": "at", "location": "at", "pos": "at", "center": "at", "centre": "at",
            "rotation": "rot", "rotate": "rot", "colour": "color", "radius": "r", "height": "h"}


def _forgiving(fn):
    import functools
    import inspect
    params = set(inspect.signature(fn).parameters)

    @functools.wraps(fn)
    def wrapper(*args, **kw):
        for wrong, right in _ALIASES.items():
            if wrong in kw and wrong not in params and right in params and right not in kw:
                kw[right] = kw.pop(wrong)
        extra = [k for k in kw if k not in params]
        for k in extra:                                # a wrong option shouldn't cost a whole run
            kw.pop(k)
        if extra:
            print(f"Note: {fn.__name__}() has no option {', '.join(extra)} (ignored). "
                  f"Its options: {', '.join(p for p in params if p != 'name')}.")
        return fn(*args, **kw)
    return wrapper


def make_round(part, axis: str | None = None):
    """Swap a part for a cylinder of the same size, colour and place (a square seat that should be round,
    a flat bar that should be a tube). axis: the cylinder's direction; default = the part's longest side
    when it is a bar, else upright."""
    obj = _obj(part)
    lo, hi = _bounds([obj])
    size, mid = hi - lo, (lo + hi) / 2
    if axis is None:
        longest = max(range(3), key=lambda i: size[i])
        axis = "xyz"[longest] if size[longest] > 1.8 * sorted(size)[1] else "z"
    i = "xyz".index(axis)
    other = [size[j] for j in range(3) if j != i]
    mats = list(obj.data.materials)
    name = obj.name
    delete(obj)
    new = cylinder(name, r=sum(other) / 4, h=size[i], at=tuple(mid),
                   rot={"x": (0, 90, 0), "y": (90, 0, 0), "z": (0, 0, 0)}[axis])
    for m_ in mats:
        new.data.materials.append(m_)
    return new


def make_square(part):
    """Swap a part for a box of the same size, colour and place (a round base that should be square)."""
    obj = _obj(part)
    lo, hi = _bounds([obj])
    mats = list(obj.data.materials)
    name = obj.name
    delete(obj)
    new = box(name, tuple(hi - lo), at=tuple((lo + hi) / 2), bevel=0.01 * min(hi - lo))
    for m_ in mats:
        new.data.materials.append(m_)
    return new


__all__ += ["make_round", "make_square"]


for _n in ("box", "cylinder", "cone", "sphere", "torus", "lathe", "extrude", "tube", "hull_from_views", "from_picture",
           "duplicate", "color"):
    globals()[_n] = _forgiving(globals()[_n])
color_ = color
