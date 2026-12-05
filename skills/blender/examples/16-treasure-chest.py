# 16 Treasure chest - a pirate chest: plank box, rounded lid, iron bands, brass corners and lock
# Real size: 0.82 x 0.55 x 0.645 m
# Teaches: a half cylinder (cylinder laid along X, lower half cut off with a box), bands that wrap a
#          curved lid the same way, stacked planks over a dark core, small details on the front
# Parts plan:
#   part       | maker                    | size                | centre             | colour
#   core       | box                      | 0.78 x 0.48 x 0.38  | 0, 0, 0.19         | dark #3a2412
#   planks x3  | box                      | 0.8 x 0.5 x 0.12    | z 0.06/0.19/0.32   | wood #7b4a26
#   lid        | cylinder rot (0,90,0)+cut| r 0.255, 0.8 long   | axis at z 0.38     | wood #8a5530
#   lid bands  | half cylinder x4         | r 0.27, 0.06 / 0.03 | x +-0.25, +-0.385  | iron #4a4c52
#   base bands | box x2                   | 0.06 x 0.51 x 0.385 | x +-0.25           | iron
#   rims       | box x2                   | 0.82 x 0.52 x 0.035 | z 0.0175 / 0.3625  | iron
#   corners x4 | box                      | 0.045 x 0.045 x 0.38| base corners       | brass #c9a03c
#   lock       | box + keyhole + hasp     | 0.12 x 0.025 x 0.16 | 0, -0.262, 0.36    | brass, keyhole #111111
# Steps: 1) base = dark core + 3 planks with 1 cm gaps (the gaps read as dark lines).
#   2) lid: a cylinder of radius = half the depth, laid along X with its axis on top of the base;
#   a box cuts away its lower half. 3) iron bands: a slightly bigger box round the base and a slightly
#   bigger half cylinder round the lid, at the same x. 4) brass corners, lock plate, keyhole, hasp.
#   5) review: the smooth lid looked like one bent sheet, not wood, so it uses 12 sides (6 plank faces)
#   with crisp edges; the 12-sided bands then sank into the lid's corners until their radius went from
#   0.262 to 0.27; thin end bands frame the lid's plain ends.

reset()
IRON, BRASS = "#4a4c52", "#c9a03c"

# Base: a dark core with three planks stacked on it (the 1 cm gaps show the core).
box("core", (0.78, 0.48, 0.38), at=(0, 0, 0.19), color="#3a2412")
for i in range(3):
    box(f"plank{i}", (0.8, 0.5, 0.12), at=(0, 0, 0.06 + i * 0.13), bevel=0.008, color="#7b4a26")

# Lid: a cylinder laid along X, axis on top of the base, with its lower half cut away.
# 12 sides: the 6 flat faces left on the half read as 6 lid planks; flat() keeps their edges crisp.
lid = cylinder("lid", r=0.255, h=0.8, at=(0, 0, 0.38), rot=(0, 90, 0), verts=12, color="#8a5530")
cut(lid, box("lid_cut", (1.0, 1.0, 0.5), at=(0, 0, 0.13)))
flat(lid, 20)

# Iron bands: half cylinders hugging the lid (two in the middle, thinner ones on the ends) and boxes
# hugging the base. Radius 0.27: a 12-sided band must clear the lid's corners, not just its faces.
for x, w in ((-0.385, 0.03), (-0.25, 0.06), (0.25, 0.06), (0.385, 0.03)):
    band = cylinder(f"band_lid{x}", r=0.27, h=w, at=(x, 0, 0.38), rot=(0, 90, 0), verts=12, color=IRON)
    cut(band, box(f"band_cut{x}", (0.2, 1.0, 0.5), at=(x, 0, 0.13)))
    flat(band, 20)
for x in (-0.25, 0.25):
    box(f"band_base{x}", (0.06, 0.51, 0.385), at=(x, 0, 0.1875), color=IRON)
for z in (0.0175, 0.3625):                     # rims round the bottom and the top of the base
    box(f"rim{z}", (0.82, 0.52, 0.035), at=(0, 0, z), bevel=0.004, color=IRON)

# Brass corners on the four upright edges.
for x in (-0.4, 0.4):
    for y in (-0.25, 0.25):
        color(box(f"corner{x}{y}", (0.045, 0.045, 0.38), at=(x, y, 0.19), bevel=0.006), BRASS, 0.3, 0.9, "brass")

# Lock: a brass plate across the lid line, a keyhole, and the hasp coming down from the lid.
color(box("lock_plate", (0.12, 0.025, 0.16), at=(0, -0.262, 0.34), bevel=0.006), BRASS, 0.3, 0.9, "brass")
cylinder("keyhole", r=0.012, h=0.01, at=(0, -0.276, 0.35), rot=(90, 0, 0), color="#111111")
box("keyhole_slot", (0.01, 0.01, 0.03), at=(0, -0.276, 0.33), color="#111111")
color(box("hasp", (0.05, 0.035, 0.09), at=(0, -0.257, 0.41), bevel=0.005), BRASS, 0.3, 0.9, "brass")

ground()
