# 17 Low-poly tree - a stylised game tree: faceted trunk, two branches, clustered leafy blobs
# Real size: 3.9 x 3.4 x 5.1 m
# Teaches: low segment counts + flat(part, 1) for the faceted low-poly look, tapered cylinders (r2),
#          tilting a cylinder with rot and placing its centre half-way along its direction
# Parts plan:
#   part      | maker                   | size              | centre            | colour
#   trunk     | cylinder verts=7, r2    | r 0.26->0.16, h 2.6 | 0, 0, 1.3       | #7a4a2a
#   root      | cone verts=7            | r 0.42->0.24, h 0.3 | 0, 0, 0.15      | #6b4024
#   branch_L/R| cylinder, tilted 40 deg | r 0.11->0.06, l 1.1 | from z 1.8 out  | #7a4a2a
#   leaves_*  | sphere segments=8, tilted | r 0.55-1.05, z squash 0.85 | crown z 2.8-4 | 6 greens
# Steps: 1) trunk and root flare 2) branches: base point + direction * length/2 = centre
#   3) leaf blobs over the trunk top and each branch tip, overlapping so the crown reads as one mass
#   4) flat(part, 1) on every part so each facet catches light. Review of run 1: the blobs showed
#   neat horizontal bands (all UV spheres facing the same way) and read as stacked balls -> gave each
#   blob its own tilt, more overlap, and a sixth small blob at the front to break the outline.

reset()
BARK, BARK_DARK = "#7a4a2a", "#6b4024"

trunk = cylinder("trunk", r=0.26, r2=0.16, h=2.6, at=(0, 0, 1.3), verts=7, color=BARK)
root = cone("root", r1=0.42, r2=0.24, h=0.3, at=(0, 0, 0.15), verts=7, color=BARK_DARK)

# Branches: start on the trunk at z 1.8, lean out 40 degrees to each side
L = 1.1
for side, s in (("L", -1), ("R", 1)):
    a = math.radians(40)
    base = Vector((s * 0.08, 0, 1.8))
    tip_dir = Vector((s * math.sin(a), 0, math.cos(a)))
    cylinder(f"branch_{side}", r=0.11, r2=0.06, h=L, at=base + tip_dir * (L / 2),
             rot=(0, s * 40, 0), verts=6, color=BARK)

# Crown: overlapping faceted blobs (centre, top, both branch tips, one at the back)
leaves = [  # name, radius, centre, squash, tilt (breaks up the even bands), colour
    ("leaves_mid",  1.05, (0.0, 0.0, 3.15),   (1.0, 1.0, 0.85), (20, 10, 15), "#4e9c34"),
    ("leaves_top",  0.80, (0.15, 0.1, 3.95),  (1.0, 1.0, 0.9),  (-15, 25, 40), "#6bbb45"),
    ("leaves_L",    0.72, (-0.95, -0.1, 2.8), (1.0, 1.0, 0.85), (10, -20, 70), "#3f8a2c"),
    ("leaves_R",    0.78, (0.95, -0.15, 2.85),(1.0, 1.0, 0.85), (-25, 15, 10), "#5cab3c"),
    ("leaves_back", 0.75, (-0.1, 0.7, 3.35),  (1.0, 1.0, 0.9),  (30, 0, 55), "#468f30"),
    ("leaves_front",0.55, (0.3, -0.7, 3.45),  (1.0, 1.0, 0.9),  (0, 30, 20), "#62b33f"),
]
for name, r, c, sq, tilt, col in leaves:
    sphere(name, r=r, at=c, scale=sq, rot=tilt, segments=8, color=col)

for p in parts():
    flat(p, 1)          # every facet sharp: the low-poly look

ground()
