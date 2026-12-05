# 08 Barrel - an oak wine barrel with a bulging belly, iron hoops and a bung
# Real size: 0.66 x 0.66 x 0.90 m (0.56 across the ends)
# Teaches: lathe profile from a formula (parabola bulge); recessed ends with a rim (the staves stand
#   past the head); flat shading on few segments so every face reads as a wooden stave;
#   torus hoops sized to the profile at their height, flattened with scale()
# Parts plan:
#   part        | maker                 | size                   | centre              | colour
#   body        | lathe, 24 segments    | r 0.28 -> 0.33, h 0.90 | 0, 0, 0.45          | #9c6b3c oak
#   hoop (x4)   | torus, scale z 4      | R = body r + 0.002     | z 0.07/0.24/0.66/0.83| #4a4a4e iron
#   seam (x3)   | box                   | across the head        | z 0.872             | #5a3a1e
#   bung        | cylinder rot 90       | r 0.022, h 0.03        | 0, -0.33, 0.45      | #6e4a2a
# Steps: 1) radius(z) = belly - (belly - end) * (2z/H - 1)^2 gives a smooth bulge, widest in the
#   middle. 2) Profile: bottom head (recessed 3 cm), out to the bottom rim, up the bulging side,
#   over the top rim and down to the top head. 3) 24 segments with smooth_=False: each flat face is
#   one stave. 4) Hoops: torus at 4 heights, R from radius(z) so they hug the wood, scaled in Z
#   into flat bands. 5) Seams on the top head and a bung on the belly. 6) Review: hoops must touch
#   the staves all round (TOP and FRONT views), the head must sit below the rim (hollow ends).
#   First run: torus r 0.008 scaled 2.5 looked like fat black pipes, so the hoops are now r 0.005
#   scaled 4 (thin flat bands, half sunk into the wood) in a lighter iron grey.

reset()

H, END, BELLY = 0.90, 0.28, 0.33              # height, radius at the ends, radius at the middle
REC = 0.03                                    # how far the heads sit below the rim

def radius(z):
    return BELLY - (BELLY - END) * (2 * z / H - 1) ** 2

side = [(radius(H * k / 12), H * k / 12) for k in range(13)]          # the bulging side, 13 points
inner = END - 0.018                                                   # head radius (stave 18 mm)
profile_pts = ([(0, REC), (inner, REC), (inner, 0.004), (inner + 0.004, 0)] + side +
               [(inner + 0.004, H), (inner, H - 0.004), (inner, H - REC), (0, H - REC)])
body = lathe("body", profile_pts, segments=24, smooth_=False)         # flat faces = staves
color(body, "#9c6b3c", rough=0.7)

for i, z in enumerate((0.07, 0.24, H - 0.24, H - 0.07)):
    hoop = torus(f"hoop_{i}", R=radius(z) + 0.002, r=0.005, at=(0, 0, z), major=48, minor=8)
    scale(hoop, (1, 1, 4))                                            # flat iron band, 4 cm tall
    color(hoop, "#4a4a4e", rough=0.5, metal=1, name="iron")

for i, x in enumerate((-0.12, 0.0, 0.12)):                            # plank seams on the top head
    seam = box(f"seam_{i}", (2 * math.sqrt(inner ** 2 - x ** 2) - 0.01, 0.004, 0.002),
               at=(x, 0, H - REC + 0.001), rot=(0, 0, 90))
    color(seam, "#5a3a1e", rough=0.8, name="seam")

bung = cylinder("bung", r=0.022, h=0.03, at=(0, -BELLY + 0.005, H / 2), rot=(90, 0, 0), bevel=0.003)
color(bung, "#6e4a2a", rough=0.8)

ground()
