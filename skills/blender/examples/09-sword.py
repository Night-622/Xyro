# 09 Sword - a straight one-handed arming sword, standing point up
# Real size: 0.22 x 0.06 x 1.03 m
# Teaches: extrude() of a pointed outline, a fuller groove with cut(), wrapped grip with torus + array()
# Parts plan:
#   part   | maker              | size                | centre          | colour
#   blade  | extrude front, cut | 0.05 x 0.007 x 0.79 | 0, 0, 0.395     | steel #c9ced6 metal
#   guard  | extrude front      | 0.22 x 0.03 x 0.045 | 0, 0, 0         | brass #b08d3c metal
#   grip   | cylinder           | r 0.016, h 0.17     | 0, 0, -0.1      | leather #4a2e1c
#   wraps  | torus + array x10  | R 0.016, r 0.0025   | along the grip  | dark leather #3a2314
#   pommel | lathe              | r 0.028, h 0.055    | 0, 0, -0.21     | brass
# Steps: 1) blade outline from the guard up: straight sides, then a taper to a sharp point.
#   2) guard sits at z=0 so everything is measured from it; grip hangs below, pommel caps it.
#   3) review: the blade looked like a flat plank, so a fuller groove was cut down both faces; the
#      first groove (0.8 mm) was invisible, 1.5 mm deep shows. 4) a plain cylinder grip looked like a
#      broom handle, so leather wraps were added: one torus, repeated up the grip with array().

reset()

# Blade: outline seen from the front (u = x, v = z), 0.05 wide, point at the top.
blade_pts = [(-0.025, 0.0), (0.025, 0.0), (0.022, 0.62), (0.0, 0.79), (-0.022, 0.62)]
blade = extrude("blade", blade_pts, depth=0.007, bevel=0.0015)
color(blade, "#c9ced6", rough=0.3, metal=1)
# Fuller: a 1.5 mm groove down each face (a box that sinks into the face).
for side, y in (("f", -0.0045), ("b", 0.0045)):
    cut(blade, box("fuller_" + side, (0.014, 0.004, 0.52), at=(0, y, 0.3), bevel=0.001))

# Crossguard: a bar with slightly lowered, rounded tips.
guard_pts = [(-0.11, -0.03), (-0.09, -0.022), (-0.03, -0.015), (0.03, -0.015), (0.09, -0.022), (0.11, -0.03),
             (0.112, -0.012), (0.09, -0.002), (0.03, 0.015), (-0.03, 0.015), (-0.09, -0.002), (-0.112, -0.012)]
guard = extrude("guard", guard_pts, depth=0.03, bevel=0.004)
color(guard, "#b08d3c", rough=0.35, metal=1)

# Grip: leather core with raised wraps every 1.73 cm (one ring, repeated 10 times with array).
cylinder("grip", r=0.016, h=0.17, at=(0, 0, -0.1), color="#4a2e1c")
wrap = torus("wraps", R=0.016, r=0.0025, at=(0, 0, -0.178), color="#3a2314")
array(wrap, 10, offset=(0, 0, 0.0173))

# Pommel: a turned disc-ball shape that caps the grip.
pommel = lathe("pommel", [(0.0, -0.24), (0.018, -0.238), (0.028, -0.222), (0.028, -0.206),
                          (0.018, -0.19), (0.012, -0.185), (0.0, -0.185)])
color(pommel, "#b08d3c", rough=0.35, metal=1)

ground()
