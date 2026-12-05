# 24 Game controller - a gamepad lying on the table: rounded body with two grips, d-pad, 4 face
#    buttons, two thumbsticks, shoulder bumpers. Grips point to the front (-Y, towards the player).
# Real size: 0.16 x 0.11 x 0.056 m
# Teaches: extrude(view="top") of a symmetric outline built from one half (mirrored point list),
#          bevel() + flat() for a soft rounded slab, overlapping ellipsoids for the grips, laying out
#          small parts on a top surface from a few centre points
# Parts plan:
#   part         | maker                          | size                  | centre                | colour
#   body         | extrude top outline, bevel     | 0.158, 0.098, 0.028   | 0, 0, 0.02            | #e9ecf0
#   grip_L/R     | sphere, squashed, tilted       | r 0.02                | +-0.055, -0.04, 0.012 | #e9ecf0
#   dpad_h/v     | box bevel (a cross)            | 0.024 x 0.008 x 0.005 | -0.05, 0.012, top     | #2a2c31
#   btn_Y/B/A/X  | cylinder bevel                 | r 0.0055, h 0.005     | round 0.05, 0.012     | yellow/red/green/blue
#   stick_L/R    | cylinder base + stem + cap     | cap r 0.012           | +-0.026, -0.013, top  | #2a2c31
#   bumper_L/R   | box bevel                      | 0.03, 0.012, 0.01     | +-0.05, 0.034, 0.028  | #2a2c31
#   start/select/home | small boxes, cylinder      | -                     | centre of the top     | #2a2c31 / #3fa7ff
# Steps: 1) half outline (x >= 0) from the back centre round the shoulder, down the grip and back
#   to the front centre; the left half is the same points with -x, reversed 2) extrude 28 mm thick,
#   bevel the rim, then grip bulbs underneath so the hands have something to hold 3) controls on the
#   top surface TOP = 0.034: d-pad left, face buttons right, sticks lower and closer in.
#   Review of run 1: the grip bulbs were too big and poked out past the outline in the TOP view and
#   far forward in the RIGHT view -> smaller, kept inside the grip outline, tilted so the front dips.

reset()
WHITE, DARK = "#e9ecf0", "#2a2c31"
TOP = 0.034                                    # z of the body's top surface

half = [(0.0, 0.034), (0.03, 0.035), (0.05, 0.034), (0.063, 0.03), (0.072, 0.022), (0.077, 0.01),
        (0.079, -0.005), (0.079, -0.022), (0.076, -0.04), (0.07, -0.054), (0.06, -0.062), (0.048, -0.063),
        (0.038, -0.057), (0.031, -0.044), (0.024, -0.03), (0.013, -0.022), (0.0, -0.02)]
outline_pts = half + [(-x, y) for x, y in reversed(half[1:-1])]
body = extrude("body", outline_pts, depth=0.028, at=(0, 0, 0.02), view="top", color=WHITE)
bevel(body, 0.009, 4)                          # soft rim all round (then smooth-shaded)
color(body, WHITE, rough=0.4)

for side, s in (("L", -1), ("R", 1)):          # grip bulbs under the handles
    sphere(f"grip_{side}", r=0.02, at=(s * 0.055, -0.04, 0.012), scale=(0.8, 1.2, 0.75),
           rot=(15, 0, s * -12), color=WHITE)     # +X rot: the front (-Y) end dips down

# D-pad: a cross of two boxes in a shallow dark well
cylinder("dpad_well", r=0.017, h=0.002, at=(-0.05, 0.012, TOP), color="#c9cdd3")
box("dpad_h", (0.025, 0.008, 0.005), at=(-0.05, 0.012, TOP + 0.002), bevel=0.0015, color=DARK)
box("dpad_v", (0.008, 0.025, 0.005), at=(-0.05, 0.012, TOP + 0.002), bevel=0.0015, color=DARK)

# Face buttons: Y top (back), B right, A bottom (front), X left
for name, (dx, dy), col in (("Y", (0, 0.011), "#f4c430"), ("B", (0.011, 0), "#e74c3c"),
                            ("A", (0, -0.011), "#2ecc71"), ("X", (-0.011, 0), "#3498db")):
    cylinder(f"btn_{name}", r=0.0055, h=0.005, at=(0.05 + dx, 0.012 + dy, TOP + 0.002), bevel=0.0015, color=col)

# Thumbsticks: base ring, stem, dished cap
for side, s in (("L", -1), ("R", 1)):
    x, y = s * 0.026, -0.013
    cylinder(f"stick_base_{side}", r=0.012, h=0.003, at=(x, y, TOP + 0.001), color="#c9cdd3")
    cylinder(f"stick_stem_{side}", r=0.005, h=0.008, at=(x, y, TOP + 0.005), color=DARK)
    cylinder(f"stick_cap_{side}", r=0.0115, h=0.004, at=(x, y, TOP + 0.011), bevel=0.0015, color=DARK)
    box(f"bumper_{side}", (0.03, 0.012, 0.01), at=(s * 0.05, 0.033, 0.028), bevel=0.004, color=DARK)

# Small centre buttons
box("select", (0.007, 0.004, 0.002), at=(-0.013, 0.018, TOP + 0.001), bevel=0.0009, color=DARK)
box("start", (0.007, 0.004, 0.002), at=(0.013, 0.018, TOP + 0.001), bevel=0.0009, color=DARK)
cylinder("home", r=0.0055, h=0.003, at=(0, 0.004, TOP + 0.001), bevel=0.001, color="#3fa7ff")

ground()
