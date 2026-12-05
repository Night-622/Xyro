# 07 Desk Lamp - a desk lamp with a weighted round base, a bent chrome arm and a tilted shade
# Real size: 0.16 x 0.44 x 0.44 m (the head reaches 0.33 m forward of the base)
# Teaches: lathe for a base; tube() through points for a bent arm; a hollow cone shade from a
#   lathe profile that goes down the inside and up the outside; tilting a part with rot and
#   working out where its top ends up (sin/cos) so it meets the arm; a bulb inside the shade
# Parts plan:
#   part   | maker            | size                 | centre                 | colour
#   base   | lathe            | r 0.08, h 0.04       | 0, 0.03, 0.02          | #1f5f5b painted
#   switch | cylinder         | r 0.008, h 0.012     | 0.045, 0.03, 0.03      | #222222
#   arm    | tube r 0.008     | 0.04 -> 0.45 high    | bends forward (-Y)     | #b8bcc2 chrome
#   joint  | sphere           | r 0.016              | arm end                | #b8bcc2 chrome
#   shade  | lathe (hollow)   | r 0.075, h 0.127     | tilted 35 deg, forward | #1f5f5b painted
#   bulb   | sphere           | r 0.024              | inside the shade       | #fff3c4
# Steps: 1) Base: a low, wide lathe (heavy so the lamp won't tip). 2) Arm: tube from the top of
#   the base up, then curving forward to the head. 3) Shade: profile starts at the closed top
#   inside, runs down the inner wall, round the rim and back up the outside (4 mm wall), so it is
#   open at the bottom. 4) Tilt it 35 degrees forward; its top point moves, so place the shade so
#   that point lands on the arm end, and cover the joint with a ball. 5) Review: look up into
#   the shade in the 3/4 view (must be hollow, bulb inside) and check the arm meets base and shade.

reset()

PAINT, CHROME = "#1f5f5b", "#b8bcc2"

base = lathe("base", [(0, 0), (0.077, 0), (0.08, 0.004), (0.08, 0.014), (0.07, 0.028),
                      (0.02, 0.034), (0.014, 0.04), (0, 0.04)], at=(0, 0.03, 0))
color(base, PAINT, rough=0.35, name="paint")
switch = cylinder("switch", r=0.008, h=0.012, at=(0.045, 0.03, 0.03), bevel=0.002)
color(switch, "#222222", rough=0.5)

end = Vector((0, -0.2, 0.40))                 # where the arm meets the head
arm = tube("arm", [(0, 0.03, 0.035), (0, 0.04, 0.22), (0, 0.0, 0.38), (0, -0.12, 0.43), end], r=0.008)
color(arm, CHROME, rough=0.25, metal=1, name="chrome")
joint = sphere("joint", r=0.016, at=end)
color(joint, CHROME, rough=0.25, metal=1, name="chrome")

# Hollow shade: down the inside, round the rim, up the outside (both ends at radius 0 = closed top)
TOP = 0.127
shade_profile = [(0, 0.108), (0.018, 0.105), (0.071, 0.0), (0.075, 0.002), (0.022, 0.115),
                 (0.012, 0.125), (0, TOP)]
tilt = 35                                     # rot x = -35: top leans back, opening faces forward
up = Vector((0, math.sin(math.radians(tilt)), math.cos(math.radians(tilt))))
origin = end - up * TOP                       # so the shade's top point sits on the arm end
shade = lathe("shade", shade_profile, at=origin, rot=(-tilt, 0, 0))
color(shade, PAINT, rough=0.35, name="paint")

bulb = sphere("bulb", r=0.024, at=origin + up * 0.06, scale=(1, 1, 1.25), rot=(-tilt, 0, 0))
color(bulb, "#fff3c4", rough=0.1)

ground()
