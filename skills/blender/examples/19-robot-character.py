# 19 Robot character - a boxy, friendly game robot: big head with glowing eyes and antenna, chunky body
# Real size: 0.72 x 0.32 x 1.41 m
# Teaches: building ONE side (left arm, left leg) where it really goes and mirror(part) for the other;
#          bevelled boxes for a toy look; stacking parts top-to-bottom so every part touches the next
# Parts plan:
#   part        | maker                 | size (x, y, z)      | centre             | colour
#   foot_L      | box bevel             | 0.17, 0.26, 0.08    | -0.11, -0.03, 0.04 | #2c3e50
#   leg_L       | cylinder              | r 0.05, h 0.3       | -0.11, 0, 0.23     | #7f8c8d
#   hips        | box bevel             | 0.34, 0.2, 0.1      | 0, 0, 0.42         | #2c3e50
#   body        | box bevel             | 0.46, 0.3, 0.42     | 0, 0, 0.68         | #f39c12
#   chest_panel | box + 3 light buttons | 0.24, 0.02, 0.14    | 0, -0.15, 0.74     | #ecf0f1
#   arm_L       | sphere + 2 cylinders + hand box | r 0.045 | x -0.3, z 0.45-0.82 | #7f8c8d / #f39c12
#   neck        | cylinder              | r 0.05, h 0.08      | 0, 0, 0.92         | #7f8c8d
#   head        | box bevel             | 0.4, 0.3, 0.3       | 0, 0, 1.1          | #f39c12
#   visor, eyes | box / cylinders       | 0.3 x 0.12 / r 0.04 | front of head      | #1b2631 / #4ee6ff
#   ears, antenna | cylinders + sphere  | -                   | sides / top        | #2c3e50 / #e74c3c
# Steps: 1) legs and feet (feet stick out at the front, -Y) 2) hips, body, neck, head stacked so each
#   bottom = the top of the part below 3) left arm chain, then mirror() every left part across x = 0
#   4) face, chest panel, antenna. Review of run 1: the arms and legs were first join()ed into one
#   part and mirrored, and the hands and knees came out at double their distance (floating boxes
#   beside the robot) -> mirror each part on its own; knees now sit on the shins.
#   Run 2: hands were tiny stubs -> bigger, rounder hand blocks.

reset()
ORANGE, DARK, GREY, GLOW = "#f39c12", "#2c3e50", "#7f8c8d", "#4ee6ff"

# --- left leg (mirrored later)
foot = box("foot_L", (0.17, 0.26, 0.08), at=(-0.11, -0.03, 0.04), bevel=0.025, color=DARK)
shin = cylinder("leg_L", r=0.05, h=0.3, at=(-0.11, 0, 0.23), color=GREY)
knee = box("knee_L", (0.13, 0.15, 0.1), at=(-0.11, 0, 0.2), bevel=0.02, color=ORANGE)
for p in (foot, shin, knee):
    mirror(p, "x")          # copies it to the other side of x = 0

# --- torso
box("hips", (0.34, 0.2, 0.1), at=(0, 0, 0.42), bevel=0.02, color=DARK)
box("body", (0.46, 0.3, 0.42), at=(0, 0, 0.68), bevel=0.04, color=ORANGE)
box("chest_panel", (0.24, 0.02, 0.14), at=(0, -0.15, 0.74), bevel=0.01, color="#ecf0f1")
for k, col in enumerate(("#e74c3c", "#f1c40f", "#2ecc71")):
    cylinder(f"chest_light_{k + 1}", r=0.022, h=0.02, at=(-0.07 + 0.07 * k, -0.163, 0.74), rot=(90, 0, 0), color=col)

# --- left arm (mirrored later): shoulder ball, upper arm, elbow, forearm, hand
shoulder = sphere("shoulder_L", r=0.07, at=(-0.29, 0, 0.83), color=DARK)
upper = cylinder("upper_L", r=0.042, h=0.18, at=(-0.3, 0, 0.72), color=GREY)
elbow = sphere("elbow_L", r=0.05, at=(-0.3, 0, 0.62), color=DARK)
fore = box("fore_L", (0.1, 0.11, 0.17), at=(-0.3, 0, 0.53), bevel=0.025, color=ORANGE)
hand = box("hand_L", (0.09, 0.12, 0.09), at=(-0.3, 0, 0.405), bevel=0.03, color=DARK)
for p in (shoulder, upper, elbow, fore, hand):
    mirror(p, "x")

# --- head
cylinder("neck", r=0.05, h=0.08, at=(0, 0, 0.92), color=GREY)
box("head", (0.4, 0.3, 0.3), at=(0, 0, 1.1), bevel=0.05, color=ORANGE)
box("visor", (0.32, 0.02, 0.13), at=(0, -0.15, 1.11), bevel=0.012, color="#1b2631")
for side, s in (("L", -1), ("R", 1)):
    cylinder(f"eye_{side}", r=0.035, h=0.02, at=(s * 0.075, -0.162, 1.11), rot=(90, 0, 0), color=GLOW)
    cylinder(f"ear_{side}", r=0.055, h=0.04, at=(s * 0.215, 0, 1.1), rot=(0, 90, 0), bevel=0.008, color=DARK)
box("mouth", (0.12, 0.012, 0.02), at=(0, -0.152, 1.01), color="#1b2631")
cylinder("antenna", r=0.01, h=0.12, at=(0, 0, 1.31), color=GREY)
sphere("antenna_tip", r=0.03, at=(0, 0, 1.38), color="#e74c3c")

ground()
