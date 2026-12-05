# 12 Rocket - a retro toy rocket standing on three fins
# Real size: 0.46 x 0.40 x 0.9 m
# Teaches: lathe() for body, nose and a hollow nozzle bell; extrude() a fin outline offset from the
#          axis and spin copies with rot (fins round the body); a round window (torus + disc)
# Parts plan:
#   part   | maker                | size               | centre             | colour
#   body   | lathe                | r 0.132, h 0.51    | 0, 0, 0.375        | cream #f2efe6
#   nose   | lathe                | r 0.112, h 0.275   | 0, 0, 0.76         | red #d8342c
#   band   | torus                | R 0.112, r 0.008   | 0, 0, 0.627        | steel #b8bcc2
#   fins   | extrude front x3     | 0.19 x 0.02 x 0.40 | spun 120 deg apart | red
#   window | torus + cylinder     | R 0.04             | 0, -0.128, 0.40    | steel / glass #8fd3f0
#   nozzle | lathe (bell, hollow) | r 0.095, h 0.09    | 0, 0, 0.08         | dark steel #3b3f45
# Steps: 1) body profile bottom to top, widest a third of the way up, then the nose as its own lathe
#   so it gets its own colour (a steel band hides the seam). 2) fin outline drawn on the +X side with its
#   root sunk into the body; the part sits on the axis (at = 0), so rot=(0, 0, angle) swings it round.
#   3) fins reach below the nozzle so the rocket stands on them. 4) window faces the front (-Y).
#   5) review: straight-edged fins looked stiff, so the outline got more points for a swept curve.

reset()
CREAM, RED, STEEL = "#f2efe6", "#d8342c", "#b8bcc2"

# Body and nose: profiles are (radius, z) from bottom to top.
lathe("body", [(0.0, 0.12), (0.08, 0.12), (0.105, 0.17), (0.125, 0.26), (0.132, 0.36), (0.13, 0.46),
               (0.122, 0.56), (0.11, 0.63)], color=CREAM)
lathe("nose", [(0.0, 0.625), (0.112, 0.625), (0.108, 0.68), (0.095, 0.74), (0.072, 0.80), (0.045, 0.85),
               (0.018, 0.885), (0.0, 0.9)], color=RED)
color(torus("band", R=0.112, r=0.008, at=(0, 0, 0.627)), STEEL, rough=0.3, metal=1)

# Fins: one outline on the +X side (root inside the body), turned to 90, 210 and 330 degrees.
fin_pts = [(0.07, 0.40), (0.12, 0.36), (0.17, 0.30), (0.21, 0.22), (0.24, 0.13), (0.255, 0.05), (0.26, 0.0),
           (0.225, 0.0), (0.2, 0.05), (0.16, 0.1), (0.11, 0.13), (0.07, 0.14)]
for k in range(3):
    extrude(f"fin{k}", fin_pts, depth=0.02, rot=(0, 0, 90 + 120 * k), bevel=0.006, color=RED)

# Round window on the front: a steel ring and a glass disc, both turned to face -Y.
color(torus("window_frame", R=0.04, r=0.01, at=(0, -0.128, 0.40), rot=(90, 0, 0)), STEEL, rough=0.3, metal=1)
color(cylinder("window_glass", r=0.04, h=0.03, at=(0, -0.12, 0.40), rot=(90, 0, 0)), "#8fd3f0", rough=0.05)

# Nozzle: a bell that flares out, with an inner wall so it is hollow.
nozzle = lathe("nozzle", [(0.06, 0.125), (0.065, 0.10), (0.085, 0.05), (0.095, 0.035), (0.08, 0.035),
                          (0.055, 0.08), (0.0, 0.09)])
color(nozzle, "#3b3f45", rough=0.4, metal=1)

ground()
