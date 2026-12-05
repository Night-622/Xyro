# 11 Crate - a wooden shipping crate with framed, braced sides and steel corner caps
# Real size: 0.635 x 0.635 x 0.635 m
# Teaches: building ONE side, then repeating it on all 4 sides with a loop that spins positions
#          (turn) and parts (rot) about Z; plank rows with array(), intersect() to trim, bevels
# Parts plan:
#   part         | maker               | size               | centre             | colour
#   core         | box                 | 0.54 cube          | 0, 0, 0            | dark gap wood #3d2814
#   side planks  | box + array x5      | 0.58 x 0.02 x 0.10 | y -0.28, z step .11| wood #ad7942
#   side frame   | box x4 per side     | battens 0.07 wide  | y -0.30, edges     | darker #86592e
#   brace        | box rot, intersect  | 0.7 x 0.02 x 0.07  | y -0.30            | #86592e
#   lid / bottom | same, lying flat    | 0.58 x 0.10 x 0.02 | z +-0.28 / +-0.30  | same
#   caps         | box x8              | 0.075 cube         | +-0.28 each axis   | steel #4a4d52 metal
# Steps: 1) a dark core box makes the gaps between planks look deep. 2) design the front side only:
#   planks 0.1 tall with 1 cm gaps, battens 2 cm proud of the planks, a 45-degree brace.
#   3) wrap that in `for k in range(4)` with turn() for positions and rot=(.., .., 90*k) for parts.
#   4) lid and bottom: the same planks lying flat, at z = +s and -s. 5) review: the batten ends met
#   untidily at the corners, so steel caps cover all 8 corners; the brace's square ends lay on top of
#   the battens, so intersect() trims it to the opening (mitred ends); the wood was lightened.

reset()
S = 0.275                                     # centre line of the edge battens (crate is 0.62 m)
WOOD, FRAME, STEEL = "#ad7942", "#86592e", "#4a4d52"


def turn(x, y, z, deg):
    """Spin the point (x, y, z) by deg degrees about the Z axis."""
    a = math.radians(deg)
    return (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a), z)


box("core", (0.54, 0.54, 0.54), color="#3d2814")

for k in range(4):                            # front, right, back, left
    d = 90 * k
    plank = box(f"planks{k}", (0.58, 0.02, 0.1), at=turn(0, -0.28, -0.22, d), rot=(0, 0, d), bevel=0.003,
                color=WOOD)
    array(plank, 5, offset=(0, 0, 0.11))      # 5 planks, 0.1 tall, 1 cm gaps
    for nm, size, (x, z) in (("l", (0.07, 0.02, 0.62), (-S, 0)), ("r", (0.07, 0.02, 0.62), (S, 0)),
                             ("t", (0.62, 0.02, 0.07), (0, S)), ("b", (0.62, 0.02, 0.07), (0, -S))):
        box(f"frame{k}_{nm}", size, at=turn(x, -0.30, z, d), rot=(0, 0, d), bevel=0.005, color=FRAME)
    brace = box(f"brace{k}", (0.7, 0.02, 0.07), at=turn(0, -0.30, 0, d), rot=(0, 45, d), bevel=0.005, color=FRAME)
    intersect(brace, box(f"fit{k}", (0.48, 0.04, 0.48), at=turn(0, -0.30, 0, d), rot=(0, 0, d)))  # trim to fit

for s in (1, -1):                             # lid (s = 1) and bottom (s = -1)
    array(box(f"top{s}_planks", (0.58, 0.1, 0.02), at=(0, -0.22, 0.28 * s), bevel=0.003, color=WOOD),
          5, offset=(0, 0.11, 0))
    for nm, size, (x, y) in (("f", (0.62, 0.07, 0.02), (0, -S)), ("b", (0.62, 0.07, 0.02), (0, S)),
                             ("l", (0.07, 0.62, 0.02), (-S, 0)), ("r", (0.07, 0.62, 0.02), (S, 0))):
        box(f"top{s}_{nm}", size, at=(x, y, 0.30 * s), bevel=0.005, color=FRAME)

for x in (-1, 1):                             # steel caps on all 8 corners
    for y in (-1, 1):
        for z in (-1, 1):
            cap = box(f"cap{x}{y}{z}", (0.075, 0.075, 0.075), at=(x * 0.28, y * 0.28, z * 0.28), bevel=0.008)
            color(cap, STEEL, rough=0.45, metal=0.8, name="steel")

ground()
