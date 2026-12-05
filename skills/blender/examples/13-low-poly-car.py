# 13 Low-poly car - a small two-door coupe, pointing along +X
# Real size: 4.44 x 1.8 x 1.43 m
# Teaches: extrude() a side outline across the car's width (view="front" = the car's side), wheel arches
#          with cut(), a narrower cabin with glass, slanted windscreen boxes, 4 wheels in a loop
# Parts plan:
#   part        | maker                     | size              | centre              | colour
#   body        | extrude front, 2 arch cuts| 4.3 x 1.78 x 0.63 | 0, 0, 0.63          | blue #2f7dd1
#   cabin       | extrude front             | 2.6 x 1.5 x 0.5   | -0.45, 0, 1.17      | blue
#   side glass  | extrude front (inset)     | 2.25 x 1.52 x 0.37| -0.42, 0, 1.17      | glass #9fc9dd
#   windscreen  | box rot (0, 30, 0)        | 0.9 x 1.3 x 0.02  | on the front slope  | glass
#   rear glass  | box rot (0, -33, 0)       | 0.8 x 1.3 x 0.02  | on the back slope   | glass
#   wells       | box x2 (inside the body)  | 0.8 x 1.7 x 0.4   | x +-1.35, z 0.52    | near black #151517
#   mirrors     | box x2                    | 0.12 x 0.14 x 0.09| 0.72, +-0.82, 1.0   | blue
#   grille      | box                       | 0.03 x 0.72 x 0.12| 2.15, 0, 0.62       | dark
#   bumpers     | box x2                    | 0.12 x 1.8 x 0.2  | x +-2.16, z 0.42    | dark #2b2d31
#   lights      | box x4                    | 0.04 x 0.3 x 0.12 | front / back corners| #fff3c4 / #d8342c
#   wheels x4   | cylinder rot (90,0,0)     | r 0.33, w 0.22    | x +-1.35, y +-0.78  | tyre #1f1f22, rim #c9ccd1
# Steps: 1) side outline of the lower body (bumper to bumper, hood, trunk), extruded 1.78 wide.
#   2) arches: one long cylinder per axle cut through the body, a little bigger than the tyre.
#   3) cabin as a second, narrower outline so the sides step in like a real car; inset glass outline
#   pokes out 1 cm each side, a body-coloured B-pillar splits it. 4) wheels in a loop over x and y.
#   5) review: you could see right through the arch cuts (white sky behind the wheels), so a dark box
#   hidden inside the body fills each wheel well; mirrors and a grille were added. The big body sides
#   had a smeared highlight from the bevel's smooth shading, so flat(part, 25) keeps the faces crisp.

reset()
BLUE, GLASS, DARK = "#2f7dd1", "#9fc9dd", "#2b2d31"

# Lower body: the car's side outline (u = x along the car, v = z), extruded across the width.
body = extrude("body", [(-2.1, 0.32), (2.05, 0.32), (2.15, 0.42), (2.15, 0.62), (2.05, 0.8), (0.85, 0.94),
                        (-1.7, 0.96), (-2.1, 0.9), (-2.15, 0.7), (-2.15, 0.42)], depth=1.78, bevel=0.03)
color(body, BLUE, rough=0.3)
for x in (1.35, -1.35):                       # wheel arches, one cut per axle
    cut(body, cylinder(f"arch{x}", r=0.4, h=2.0, at=(x, 0, 0.33), rot=(90, 0, 0), verts=24))
    box(f"well{x}", (0.8, 1.7, 0.4), at=(x, 0, 0.52), color="#151517")   # dark inside the arch
flat(body, 25)                                # crisp low-poly faces, no smudged shading on the big sides

# Cabin: narrower than the body, with glass that pokes out of its sides.
cabin = extrude("cabin", [(0.9, 0.92), (0.05, 1.42), (-1.05, 1.42), (-1.8, 0.94)], depth=1.5, bevel=0.03)
color(flat(cabin, 25), BLUE, rough=0.3)
extrude("side_glass", [(0.72, 1.0), (0.08, 1.35), (-1.0, 1.35), (-1.6, 1.0)], depth=1.52, color=GLASS)
box("b_pillar", (0.09, 1.54, 0.4), at=(-0.4, 0, 1.17), color=BLUE)
box("windscreen", (0.92, 1.3, 0.02), at=(0.48, 0, 1.19), rot=(0, 30.4, 0), color=GLASS)
box("rear_glass", (0.8, 1.3, 0.02), at=(-1.43, 0, 1.19), rot=(0, -32.6, 0), color=GLASS)
for y in (0.82, -0.82):                       # door mirrors
    box(f"mirror{y}", (0.12, 0.14, 0.09), at=(0.72, y, 1.0), bevel=0.02, color=BLUE)

# Bumpers and lights.
for x in (2.16, -2.16):
    box(f"bumper{x}", (0.12, 1.8, 0.2), at=(x, 0, 0.42), bevel=0.03, color=DARK)
box("grille", (0.03, 0.72, 0.12), at=(2.15, 0, 0.62), bevel=0.01, color=DARK)
for y in (0.62, -0.62):
    box(f"headlight{y}", (0.04, 0.32, 0.12), at=(2.14, y, 0.68), bevel=0.01, color="#fff3c4")
    box(f"taillight{y}", (0.04, 0.28, 0.14), at=(-2.15, y, 0.78), bevel=0.01, color="#d8342c")

# Wheels: tyre + rim at each corner, turned to roll along X.
for x in (1.35, -1.35):
    for y in (0.78, -0.78):
        cylinder(f"tyre{x}{y}", r=0.33, h=0.22, at=(x, y, 0.33), rot=(90, 0, 0), verts=16, bevel=0.03,
                 color="#1f1f22")
        rim = cylinder(f"rim{x}{y}", r=0.19, h=0.24, at=(x, y, 0.33), rot=(90, 0, 0), verts=8)
        color(rim, "#c9ccd1", rough=0.3, metal=0.6, name="rim")

ground()
