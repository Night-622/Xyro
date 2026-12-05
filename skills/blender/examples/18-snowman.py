# 18 Snowman - three stacked snowballs with coal face, carrot nose, top hat, stick arms and a scarf
# Real size: 1.2 x 0.7 x 1.57 m (arms and hat included)
# Teaches: stacking spheres so they overlap, placing small parts ON a sphere's surface with a
#          direction vector, a cone pointing to the front with rot=(90,0,0), tube() for twigs, torus scarf
# Parts plan:
#   part        | maker              | size                 | centre              | colour
#   ball_base   | sphere, squashed   | r 0.35               | 0, 0, 0.32          | #f3f6fa
#   ball_mid    | sphere             | r 0.26               | 0, 0, 0.82          | #f3f6fa
#   ball_head   | sphere             | r 0.18               | 0, 0, 1.20          | #f3f6fa
#   eye_L/R     | sphere             | r 0.022              | on head surface     | #1c1c1c
#   nose        | cone, rot 90 X     | r 0.03, l 0.17       | front of head       | #f07a1a
#   mouth_1-5   | sphere             | r 0.013, on an arc   | on head surface     | #1c1c1c
#   button_1-3  | sphere             | r 0.025              | on mid ball surface | #1c1c1c
#   arm_L/R     | tube + twig tube   | r 0.014, ~0.4 long   | out from mid ball   | #5a3a1e
#   scarf       | torus + box tail   | R 0.14, r 0.045      | neck, z 1.05        | #c0392b
#   hat         | 2 cylinders + band | brim r 0.2, crown r 0.13 | on head top     | #1d1d1f / #c0392b
# Steps: 1) the three balls, each one sunk into the one below (no gaps, no floating head)
#   2) a helper on(centre, r, direction) puts coal and buttons exactly on the surface
#   3) nose, hat, arms, scarf. Review of run 1: the scarf tail was a small box hidden inside the
#   ring -> moved it onto the ball's surface (y = -0.225 at that height) and tilted it -18 deg so it
#   lies flat against the curve; the face looked blank -> added a coal smile on an arc.
#   Run 2: the smile read as a straight line -> wider arc.

reset()
SNOW, COAL, RED = "#f3f6fa", "#1c1c1c", "#c0392b"

base = sphere("ball_base", r=0.35, at=(0, 0, 0.32), scale=(1, 1, 0.92), color=SNOW)
mid = sphere("ball_mid", r=0.26, at=(0, 0, 0.82), color=SNOW)
head = sphere("ball_head", r=0.18, at=(0, 0, 1.20), color=SNOW)
for b in (base, mid, head):
    color(b, SNOW, rough=0.9)

def on(centre, r, direction):
    """A point on a ball's surface, in the given direction (front is -Y)."""
    return Vector(centre) + Vector(direction).normalized() * r

# Face: coal eyes and a carrot nose (cone tip points -Y after rot X 90)
for side, s in (("L", -1), ("R", 1)):
    sphere(f"eye_{side}", r=0.022, at=on((0, 0, 1.20), 0.175, (s * 0.38, -1, 0.35)), color=COAL)
sphere("nose_base", r=0.03, at=on((0, 0, 1.20), 0.17, (0, -1, 0)), color="#f07a1a")
for k in range(5):  # coal smile: 5 lumps on an arc under the nose
    a = math.radians(-60 + 30 * k)
    sphere(f"mouth_{k + 1}", r=0.013, at=on((0, 0, 1.20), 0.175, (0.6 * math.sin(a), -1, -0.2 - 0.25 * math.cos(a))), color=COAL)
cone("nose", r1=0.03, r2=0.004, h=0.17, at=(0, -0.17 - 0.085, 1.20), rot=(90, 0, 0), color="#f07a1a")

# Coal buttons down the middle ball
for k, z in enumerate((0.95, 0.83, 0.71)):
    sphere(f"button_{k + 1}", r=0.025, at=on((0, 0, 0.82), 0.255, (0, -1, (z - 0.82) / 0.26)), color=COAL)

# Stick arms: a bent twig with a small fork near the hand
for side, s in (("L", -1), ("R", 1)):
    tube(f"arm_{side}", [(s * 0.2, 0, 0.88), (s * 0.4, -0.02, 0.98), (s * 0.58, 0, 1.12)], r=0.014, color="#5a3a1e")
    tube(f"twig_{side}", [(s * 0.5, -0.01, 1.05), (s * 0.6, -0.02, 1.04)], r=0.009, color="#5a3a1e")

# Scarf: a ring round the neck plus a hanging tail
torus("scarf", R=0.135, r=0.045, at=(0, 0, 1.05), color=RED)
box("scarf_tail", (0.08, 0.03, 0.22), at=(0.09, -0.225, 0.94), rot=(-18, 0, 0), bevel=0.01, color=RED)  # lies on the ball

# Top hat sitting on the head
cylinder("hat_brim", r=0.2, h=0.02, at=(0, 0, 1.37), bevel=0.005, color="#1d1d1f")
cylinder("hat_crown", r=0.125, h=0.2, at=(0, 0, 1.47), bevel=0.006, color="#1d1d1f")
cylinder("hat_band", r=0.128, h=0.035, at=(0, 0, 1.40), color=RED)

ground()
