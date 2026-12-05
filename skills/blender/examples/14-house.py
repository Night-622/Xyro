# 14 House - a one-storey cottage with a gable roof, front door, glazed windows and a chimney
# Real size: 6.5 x 5.75 x 4.68 m
# Teaches: walls as one box with cut() openings, a helper function for repeated windows, a gable from
#          an extruded triangle (view="right"), a roof from an extruded thick chevron, a chimney
# Parts plan:
#   part     | maker                 | size             | centre            | colour
#   plinth   | box                   | 6.1 x 5.1 x 0.25 | 0, 0, 0.125       | stone #8d8a85
#   walls    | box, 5 cuts           | 6.0 x 5.0 x 2.7  | 0, 0, 1.35        | cream #f0dcb4
#   gable    | extrude right (tri)   | 6.0 x 5.0 x 1.5  | ridge at z 4.2    | cream
#   roof     | extrude right (chevron)| 6.5 x 5.7 x 1.9 | ridge at z 4.4    | tiles #9c3b2b
#   ridge    | box rot (45, 0, 0)    | 6.5 x 0.2 x 0.2  | 0, 0, 4.33        | dark tile #7a2c20
#   windows  | cut + glass + frame   | 1.0 x 1.1        | front x+-1.8, sides| glass #a9cfe0, white
#   door     | cut + box + sphere    | 0.95 x 2.05      | 0, -2.5, 1.03     | green #2f5d46, brass knob
#   chimney  | box + cap box         | 0.5 x 0.5 x 1.3  | 1.8, 0.9, 3.95    | brick #8a4b3a, cap grey
# Steps: 1) walls box on a stone plinth. 2) gable: a triangle seen from the right side, extruded the
#   length of the house; roof: the same slope, 0.15 thick, with 0.35 m eaves and 0.25 m overhang at
#   the ends. 3) window() cuts a 15 cm recess, puts glass at its back, a cross frame and a sill.
#   4) door recessed the same way, with a knob and a step. 5) chimney pokes out of the back slope.
#   6) review: the roof and door looked flat and bare, so a ridge cap (a box turned 45 degrees) and
#   two raised door panels were added; the walls were warmed from grey-cream to #f0dcb4.

reset()
WALL, WHITE = "#f0dcb4", "#f7f7f2"

box("plinth", (6.1, 5.1, 0.25), at=(0, 0, 0.125), bevel=0.02, color="#8d8a85")
walls = box("walls", (6.0, 5.0, 2.7), at=(0, 0, 1.35), color=WALL)


def window(name, x, y, nx, ny):
    """A window in the wall face at (x, y); (nx, ny) points out of the wall."""
    rz = 0 if nx == 0 else 90                 # boxes are built for the front wall, turned for side walls
    cut(walls, box(name + "_hole", (1.0, 0.3, 1.1), at=(x, y, 1.45), rot=(0, 0, rz)))
    gx, gy = x - nx * 0.13, y - ny * 0.13     # back of the 15 cm recess
    box(name + "_glass", (1.0, 0.02, 1.1), at=(gx, gy, 1.45), rot=(0, 0, rz), color="#a9cfe0")
    box(name + "_bar_v", (0.06, 0.05, 1.1), at=(gx, gy, 1.45), rot=(0, 0, rz), color=WHITE)
    box(name + "_bar_h", (1.0, 0.05, 0.06), at=(gx, gy, 1.45), rot=(0, 0, rz), color=WHITE)
    box(name + "_sill", (1.2, 0.12, 0.06), at=(x + nx * 0.04, y + ny * 0.04, 0.88), rot=(0, 0, rz),
        bevel=0.01, color=WHITE)


window("win_fl", -1.8, -2.5, 0, -1)
window("win_fr", 1.8, -2.5, 0, -1)
window("win_r", 3.0, 0, 1, 0)
window("win_l", -3.0, 0, -1, 0)

# Door: a recessed opening with a door slab, brass knob and a stone step.
cut(walls, box("door_hole", (0.95, 0.3, 2.05), at=(0, -2.5, 1.025)))
box("door", (0.95, 0.05, 2.05), at=(0, -2.38, 1.025), color="#2f5d46")
for z in (0.55, 1.45):                        # two raised panels on the door
    box(f"door_panel{z}", (0.62, 0.03, 0.7), at=(0, -2.41, z), bevel=0.01, color="#3b7358")
color(sphere("knob", 0.04, at=(0.33, -2.42, 1.0)), "#c8a24a", rough=0.3, metal=1)
box("step", (1.4, 0.4, 0.15), at=(0, -2.7, 0.075), bevel=0.02, color="#8d8a85")

# Gable: a triangle seen from the right (u = y, v = z), as long as the house.
extrude("gable", [(-2.5, 2.7), (2.5, 2.7), (0, 4.2)], depth=6.0, view="right", color=WALL)
# Roof: the same slope as a 0.15 m thick chevron, wider and longer than the walls (eaves).
roof = extrude("roof", [(-2.85, 2.49), (0, 4.2), (2.85, 2.49), (2.85, 2.665), (0, 4.375), (-2.85, 2.665)],
               depth=6.5, view="right", bevel=0.02)
color(roof, "#9c3b2b", rough=0.8)
box("ridge", (6.5, 0.2, 0.2), at=(0, 0, 4.33), rot=(45, 0, 0), color="#7a2c20")   # ridge cap on the peak

# Chimney on the back slope, with a cap.
box("chimney", (0.5, 0.5, 1.3), at=(1.8, 0.9, 3.95), color="#8a4b3a")
box("chimney_cap", (0.62, 0.62, 0.1), at=(1.8, 0.9, 4.63), bevel=0.01, color="#6d6a66")

ground()
