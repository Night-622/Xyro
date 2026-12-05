# 20 Headphones - over-ear headphones: arched headband with padding, yokes, ear cups and soft cushions
# Real size: 0.24 x 0.12 x 0.22 m
# Teaches: tube() through points computed on an arc (math.cos/sin), a torus turned with rot=(0,90,0)
#          to face sideways, building the left side and mirror(part) for the right
# Parts plan:
#   part       | maker                      | size                 | centre             | colour
#   band       | tube on a half circle, y*1.8 | R 0.105, r 0.008   | arc centre 0,0,0.12 | #2b2d31
#   band_pad   | tube on the arc top, y*2.2 | r 0.012             | inside the arc top | #3a3b40
#   yoke_L     | tube, U round the cup      | r 0.005              | x -0.105           | #b8bcc2 metal
#   cup_L      | cylinder rot (0,90,0)      | r 0.048, h 0.032     | -0.1, 0, 0.06      | #2b2d31
#   cap_L      | cylinder (outer badge)     | r 0.034, h 0.006     | -0.118, 0, 0.06    | #c0392b
#   cushion_L  | torus rot (0,90,0)         | R 0.033, r 0.014     | -0.078, 0, 0.06    | #3a3b40
#   cloth_L    | cylinder (inner fabric)    | r 0.034, h 0.004     | -0.08, 0, 0.06     | #55575d
# Steps: 1) band: 13 points on a half circle in the XZ plane (front view) 2) padding = a fatter tube
#   on the top 60 degrees of the same arc 3) left cup stack from outside in: badge, cup, cloth,
#   cushion, then a U-shaped yoke from the band end round the cup 4) mirror(p) each left part.
#   Review of run 1: the band read as a thin wire and the padding as a small sausage -> scale()d both
#   in Y into flat, wide straps; 25 arc points made 6000 faces -> 13 points look the same.

reset()
BLACK, PAD, STEEL = "#2b2d31", "#3a3b40", "#b8bcc2"
R, ZC = 0.105, 0.12                     # headband arc radius and centre height

def arc(a0, a1, n=13, r=R):
    """Points on the band's arc (front view: XZ plane), from angle a0 to a1 in degrees."""
    return [(r * math.cos(math.radians(a)), 0, ZC + r * math.sin(math.radians(a)))
            for a in (a0 + (a1 - a0) * k / (n - 1) for k in range(n))]

band = tube("band", arc(0, 180), r=0.008, color=BLACK)
pad = tube("band_pad", arc(55, 125, 8, R - 0.01), r=0.012, color=PAD)
color(pad, PAD, rough=0.9)
scale(band, (1, 1.8, 1))     # a round tube squashed into a flat strap (tube sits at the origin, so
scale(pad, (1, 2.2, 1))      # scaling only widens it front-to-back)

# --- left side (x < 0)
X = -0.1
cup = cylinder("cup_L", r=0.048, h=0.032, at=(X, 0, 0.06), rot=(0, 90, 0), bevel=0.006, color=BLACK)
cap = cylinder("cap_L", r=0.034, h=0.006, at=(X - 0.018, 0, 0.06), rot=(0, 90, 0), bevel=0.002, color="#c0392b")
cloth = cylinder("cloth_L", r=0.034, h=0.004, at=(X + 0.02, 0, 0.06), rot=(0, 90, 0), color="#55575d")
cushion = torus("cushion_L", R=0.033, r=0.014, at=(X + 0.022, 0, 0.06), rot=(0, 90, 0), color=PAD)
color(cushion, PAD, rough=0.9)
# yoke: from the band end, down and round the cup's top half, ending at the cup's front and back
yoke = tube("yoke_L", [(-R, 0, ZC), (X, 0, ZC - 0.004), (X, -0.055, 0.075), (X, -0.052, 0.06)], r=0.005, color=STEEL)
yoke2 = tube("yoke_back_L", [(X, 0, ZC - 0.004), (X, 0.055, 0.075), (X, 0.052, 0.06)], r=0.005, color=STEEL)
for y in (-0.052, 0.052):   # hinge pins where the yoke holds the cup
    cylinder(f"pin_L{'f' if y < 0 else 'b'}", r=0.007, h=0.012, at=(X, y, 0.06), rot=(90, 0, 0), color=STEEL)
for p in (yoke, yoke2):
    color(p, STEEL, rough=0.3, metal=1)

for p in [o for o in parts() if o.name.endswith(("_L", "_Lf", "_Lb"))]:
    mirror(p, "x")

ground()
