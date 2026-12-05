# 02 Wine Bottle - a Bordeaux-style green glass bottle with a paper label and a cork
# Real size: 0.075 x 0.075 x 0.31 m (with the cork standing 1 cm proud)
# Teaches: lathe profile built point by point (punt, body, smooth shoulder from a cosine curve,
#   neck, lip), hollow glass with an inner wall, a label band slightly bigger than the body, a cork
# Parts plan:
#   part   | maker    | size                 | centre            | colour
#   bottle | lathe    | r 0.0375, h 0.30     | 0, 0, 0.15        | #1f4d2b glossy glass
#   label  | cylinder | r 0.0380, h 0.09     | 0, 0, 0.10        | #efe4c6 paper
#   stripe | cylinder | r 0.0381, h 0.008    | 0, 0, 0.135       | #7a1f2b
#   cork   | cylinder | r 0.0092, h 0.04     | 0, 0, 0.29        | #c9a46c matte
# Steps: 1) Write the outside profile bottom to top: punt (the dent under the bottle), body,
#   shoulder, neck, lip ring. 2) Come back down the inside 2-3 mm in, so the bottle is hollow.
#   3) Label and stripe are cylinders a hair wider than the body, so they sit ON the glass.
#   4) The shoulder is 9 points on a cosine curve (a smooth S), not 2 points (that makes a cone).
#   5) Review: the lip ring was a hard step, so 2 more points round it; the cork sits inside the
#   neck and stands 1 cm above the lip; the label is clearly in front of the glass in every view.

reset()

BODY, NECK, H = 0.0375, 0.0145, 0.30          # body radius, neck radius, glass height
S0, S1 = 0.19, 0.24                           # shoulder starts / ends (z)

outside = [(0, 0.022), (0.022, 0.008), (0.034, 0.0), (BODY, 0.004)]       # punt + rounded heel
for k in range(9):                                                         # smooth S-shaped shoulder
    t = k / 8
    outside.append((NECK + (BODY - NECK) * (1 + math.cos(math.pi * t)) / 2, S0 + (S1 - S0) * t))
outside += [(NECK, 0.281), (0.016, 0.283), (0.0167, 0.290), (0.0163, H - 0.001), (0.0152, H)]  # lip ring

inside = [(0.0095, H), (0.0095, S1 + 0.005), (BODY - 0.003, S0 - 0.005),   # down the neck and body
          (BODY - 0.003, 0.012), (0.02, 0.012), (0, 0.026)]                # over the punt

bottle = lathe("bottle", outside + inside)
color(bottle, "#1f4d2b", rough=0.05)

label = cylinder("label", r=BODY + 0.0005, h=0.09, at=(0, 0, 0.10), verts=64)
color(label, "#efe4c6", rough=0.8)
stripe = cylinder("stripe", r=BODY + 0.0006, h=0.008, at=(0, 0, 0.135), verts=64)
color(stripe, "#7a1f2b", rough=0.6)

cork = cylinder("cork", r=0.0092, h=0.04, at=(0, 0, H + 0.01 - 0.02), bevel=0.0015)  # 1 cm above lip
color(cork, "#c9a46c", rough=0.9)

ground()
