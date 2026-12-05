# 04 Chair - a wooden dining chair with a slatted back
# Real size: 0.43 x 0.43 x 0.90 m (seat top at 0.45 m)
# Teaches: front faces -Y, so the back is at +Y; back legs run up past the seat to hold the back;
#   array() for evenly spaced back slats; apply() + mirror() for leg pairs; rails buried in legs
# Parts plan:
#   part       | maker              | size               | centre                 | colour
#   seat       | box, bevel 0.008   | 0.43, 0.43, 0.035  | 0, 0, 0.4325           | #a0703c
#   front_leg  | box (x2, mirror)   | 0.04, 0.04, 0.415  | +-0.185, -0.185, 0.2075| #7a4f28
#   back_leg   | box (x2, mirror)   | 0.04, 0.04, 0.90   | +-0.185, 0.185, 0.45   | #7a4f28
#   apron_*    | box (mirror)       | 0.35 long, 0.06    | under the seat, z 0.385| #7a4f28
#   stretcher  | box (x2, mirror)   | 0.02, 0.35, 0.025  | +-0.185, 0, 0.15       | #7a4f28
#   top_rail   | box, bevel 0.006   | 0.37, 0.025, 0.08  | 0, 0.185, 0.84         | #a0703c
#   slat (x5)  | box + array        | 0.035, 0.015, 0.36 | x -0.12..0.12, 0.185   | #a0703c
# Steps: 1) Seat at the standard 0.45 m. 2) Front legs stop under the seat; back legs go all the
#   way to 0.90 m. 3) Aprons under the seat and low stretchers tie the legs together (each one a
#   little longer than the gap, so its ends sit inside the legs). 4) Top rail between the back
#   legs, then one slat copied 5 times with array (6 cm apart). 5) Review: slats must touch both
#   the seat and the top rail; nothing may float in the RIGHT view.

reset()

SEAT_Z, S, LEG = 0.45, 0.43, 0.04           # seat top height, seat size, leg thickness
T = 0.035                                   # seat thickness
p = S / 2 - LEG / 2 - 0.01                  # leg centre: 1 cm in from the seat edge
WOOD, DARK = "#a0703c", "#7a4f28"

seat = box("seat", (S, S, T), at=(0, 0, SEAT_Z - T / 2), bevel=0.008)
color(seat, WOOD, rough=0.6, name="wood")

front_leg = box("front_leg", (LEG, LEG, SEAT_Z - T), at=(p, -p, (SEAT_Z - T) / 2), bevel=0.004)
back_leg = box("back_leg", (LEG, LEG, 0.90), at=(p, p, 0.45), bevel=0.004)
for leg in (front_leg, back_leg):
    color(leg, DARK, rough=0.6, name="frame")
    apply(leg)
    mirror(leg, "x")                        # left + right

gap = 2 * p                                 # centre-to-centre leg distance; rails are this long
az = SEAT_Z - T - 0.03                      # aprons hang 6 cm below the seat
apron_fb = box("apron_fb", (gap, 0.02, 0.06), at=(0, p, az), bevel=0.003)   # back, mirrored to front
apron_lr = box("apron_lr", (0.02, gap, 0.06), at=(p, 0, az), bevel=0.003)   # right, mirrored to left
stretcher = box("stretcher", (0.02, gap, 0.025), at=(p, 0, 0.15), bevel=0.003)
for part, axis in ((apron_fb, "y"), (apron_lr, "x"), (stretcher, "x")):
    color(part, DARK, rough=0.6, name="frame")
    apply(part)
    mirror(part, axis)

# Back: a top rail, then 5 slats from the seat up into the rail
top_rail = box("top_rail", (gap, 0.025, 0.08), at=(0, p, 0.84), bevel=0.006)
slat_h = 0.84 - 0.04 - SEAT_Z + 0.01        # seat top to rail bottom, +1 cm overlap
slat = box("slat", (0.035, 0.015, slat_h), at=(-0.12, p, SEAT_Z + slat_h / 2 - 0.005), bevel=0.003)
array(slat, 5, (0.06, 0, 0))                # -0.12, -0.06, 0, 0.06, 0.12
for part in (top_rail, slat):
    color(part, WOOD, rough=0.6, name="wood")

ground()
