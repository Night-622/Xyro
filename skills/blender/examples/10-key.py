# 10 Key - a brass house (pin-tumbler) key, standing on its edge, bow on the left
# Real size: 0.064 x 0.0022 x 0.025 m
# Teaches: building an outline in code (an arc from a loop + a row of teeth), extrude(), cut() a hole
#          and grooves
# Parts plan:
#   part     | maker              | size                   | centre            | colour
#   key      | extrude front      | 0.064 x 0.0022 x 0.025 | 0, 0, 0           | brass #d4b05a metal 0.5
#   hole     | cylinder rot 90 x  | r 0.0035, through      | -0.022, 0, 0      | (cut away)
#   groove x2| box, bevel         | 0.033 x 0.0014 x 0.0016| along the blade   | (cut away)
# Steps: 1) outline in one list: the round bow as an arc (loop over angles), the shoulder, the teeth along
#   the bottom of the blade, the slanted tip, back along the straight top edge.
#   2) extrude it 2.2 mm thick with a small bevel, then cut the ring hole and the side grooves.
#   3) review: the bow looked faceted with 15-degree steps, 6-degree steps make it round. The grooves
#      were cut but invisible (straight walls render flat from the front); bevelled cutters show them.
#      The big flat faces showed smeared, streaky shading next to the bevel; flat(key, 25) cured it.

reset()

# Bow: an arc of a circle (centre cx, radius r) from 30 degrees round the back to 330 degrees.
cx, r = -0.018, 0.0125
pts = [(cx + r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(30, 331, 6)]

# Shoulder (the stop that hits the lock), then the teeth along the bottom of the blade.
pts += [(-0.0045, -0.006), (-0.002, -0.006)]
for i, depth in enumerate([0.0028, 0.0018, 0.0034, 0.0022, 0.0016]):   # valley height of each cut
    x = -0.001 + i * 0.0055
    pts += [(x, -0.0055), (x + 0.002, -depth), (x + 0.003, -depth)]
pts += [(0.027, -0.0055), (0.032, -0.0025), (0.034, 0.0005), (0.032, 0.0035)]   # slanted tip
pts += [(-0.0045, 0.0035), (-0.0045, 0.006)]                                     # straight top edge

key = extrude("key", pts, depth=0.0022, bevel=0.0004)
color(key, "#d4b05a", rough=0.3, metal=0.5)

# Ring hole through the bow.
cut(key, cylinder("hole", r=0.0035, h=0.01, at=(cx - 0.004, 0, 0.0), rot=(90, 0, 0)))
# Grooves along the blade: one on the front face, one on the back at a different height.
cut(key, box("groove_f", (0.033, 0.0014, 0.0016), at=(0.0135, -0.0011, 0.0012), bevel=0.0005))
cut(key, box("groove_b", (0.033, 0.0014, 0.0016), at=(0.0135, 0.0011, -0.0015), bevel=0.0005))
flat(key, 25)                # keep the big flat faces flat-shaded (no smudges from the bevel)

ground()
