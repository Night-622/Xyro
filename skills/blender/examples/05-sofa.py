# 05 Sofa - a three-seat fabric sofa with soft cushions on short wooden legs
# Real size: 2.0 x 0.9 x 0.85 m (seat height about 0.5 m)
# Teaches: big bevels on boxes for upholstered shapes; bevel + smooth() for soft cushions;
#   leaning back cushions with rot; array() for a row of identical cushions; apply + mirror legs
# Parts plan:
#   part          | maker                   | size              | centre              | colour
#   base          | box, bevel 0.03         | 1.62, 0.9, 0.25   | 0, 0, 0.225         | #4f6272
#   arm (x2)      | box, bevel 0.06, mirror | 0.2, 0.9, 0.55    | +-0.9, 0, 0.375     | #4f6272
#   back          | box, bevel 0.05         | 1.6, 0.2, 0.5     | 0, 0.35, 0.6        | #4f6272
#   seat_cushion  | box + smooth, array x3  | 0.53, 0.68, 0.16  | x -0.535..0.535     | #6a7f91
#   back_cushion  | box + smooth, array x3  | 0.52, 0.16, 0.34  | y 0.17, z 0.68      | #6a7f91
#   leg (x4)      | cylinder r2, mirror xy  | r 0.025, h 0.10   | +-0.92, +-0.38, 0.05| #3b2a1e
# Steps: 1) Block the frame: base between the arms, arms at both ends, back along +Y (the front
#   faces -Y). 2) Seat cushions sit ON the base (z = base top + half cushion); back cushions
#   stand on the seat cushions and lean back 10 degrees (rot x = -10 tips the top towards +Y).
#   3) Cushions: a bevelled box, then smooth() rounds it like a stuffed cushion.
#   4) Legs last: short, tapered, dark wood, under the corners.
#   5) Review: first run the back cushions were 0.42 tall and stuck 9 cm above the backrest
#   (whole sofa 0.94 tall), so they are now 0.34 and end level with it. The arms showed faceted
#   bands on their bevels (flat() did not fix that), so the frame boxes get smooth(part, 1) too.

reset()

FABRIC, CUSHION = "#4f6272", "#6a7f91"
LEG_H, BASE_TOP = 0.10, 0.35                  # frame stands on 10 cm legs; seat deck at 0.35

base = box("base", (1.62, 0.9, BASE_TOP - LEG_H), at=(0, 0, (LEG_H + BASE_TOP) / 2), bevel=0.03)
arm = box("arm", (0.2, 0.9, 0.55), at=(0.9, 0, LEG_H + 0.275), bevel=0.06)
back = box("back", (1.6, 0.2, 0.5), at=(0, 0.35, 0.6), bevel=0.05)
for part in (base, arm, back):
    color(part, FABRIC, rough=0.9, name="fabric")
    smooth(part, 1)                           # one smooth level: soft upholstered edges
apply(arm)
mirror(arm, "x")                              # right arm -> both arms

# Seat cushions: from the front edge back to the backrest, three side by side
seat = box("seat_cushion", (0.53, 0.68, 0.16), at=(-0.535, -0.1, BASE_TOP + 0.08), bevel=0.04)
smooth(seat, 2)
array(seat, 3, (0.535, 0, 0))
color(seat, CUSHION, rough=0.95, name="cushion")

# Back cushions: standing on the seat cushions, leaning back against the backrest
seat_top = BASE_TOP + 0.16
back_c = box("back_cushion", (0.52, 0.16, 0.34), at=(-0.535, 0.17, seat_top + 0.17),
             rot=(-10, 0, 0), bevel=0.05)
smooth(back_c, 2)
array(back_c, 3, (0.535, 0, 0))
color(back_c, CUSHION, rough=0.95, name="cushion")

leg = cylinder("leg", r=0.018, r2=0.025, h=LEG_H, at=(0.92, 0.38, LEG_H / 2), bevel=0.003)
color(leg, "#3b2a1e", rough=0.5)
apply(leg)
mirror(leg, "xy")

ground()
