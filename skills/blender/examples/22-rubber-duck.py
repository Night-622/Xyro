# 22 Rubber duck - the classic yellow bath duck: round body with a perky tail, big head, orange beak
# Real size: 0.085 x 0.137 x 0.103 m (beak to tail)
# Teaches: soft organic shapes from squashed spheres (scale=), union() of blobs then smooth() to
#          soften the seam, cut() for a flat base, placing eyes on a sphere with a direction vector
# Parts plan:
#   part         | maker                          | size (x, y, z)        | centre               | colour
#   body         | sphere r 0.05, rot X 10        | 0.08, 0.1, 0.062      | 0, 0, 0.034          | #ffcc22
#   tail         | sphere rot X 35, union         | r 0.018               | 0, 0.045, 0.05       | #ffcc22
#   wing_L/R     | flat sphere                    | 0.018, 0.05, 0.03     | +-0.031, 0.012, 0.039 | #ffc20e
#   head         | sphere                         | r 0.031               | 0, -0.022, 0.082     | #ffcc22
#   beak_top/low | flat spheres                   | 0.036, 0.04, 0.014    | 0, -0.05, 0.078      | #ff7a14
#   eye_L/R      | sphere + white glint           | r 0.0055              | on head surface      | #111111
# Steps: 1) body ellipsoid, union the tail blob, smooth(), cut the bottom flat so it floats/stands
#   2) head overlapping the front of the body 3) beak as two flattened spheres (upper bigger) pushed
#   half into the face 4) eyes and glints on the head surface, wings on the sides.
#   Review of run 1: wings stuck out like ears in the FRONT view -> moved in, flatter, tilted to lie
#   on the body; pure yellow looked olive -> warmer yellow. Run 2: the tail pointed back-DOWN like a
#   paddle (rot X -40 lowers the +Y end) -> rot X +35 lifts it, smaller, and the body tilted 10 deg
#   so the back rises into the tail.

reset()
YELLOW, ORANGE = "#ffcc22", "#ff7a14"   # a warm yellow: a pure one looks olive in the shaded preview

def on(centre, r, direction):
    """A point on a sphere's surface in the given direction (front = -Y)."""
    return Vector(centre) + Vector(direction).normalized() * r

body = sphere("body", r=0.05, at=(0, 0, 0.034), scale=(0.8, 1.0, 0.62), rot=(10, 0, 0), color=YELLOW)  # back end raised
tail = sphere("tail", r=0.018, at=(0, 0.045, 0.05), scale=(0.7, 1.3, 0.6), rot=(35, 0, 0))   # +X rot lifts the +Y end
union(body, tail)
smooth(body, 1)
cut(body, box("floor_cut", (0.2, 0.2, 0.02), at=(0, 0, 0.0)))      # flat base at z = 0.01
color(body, YELLOW, rough=0.35)

for side, s in (("L", -1), ("R", 1)):
    sphere(f"wing_{side}", r=0.024, at=(s * 0.031, 0.012, 0.039), scale=(0.3, 1.0, 0.55), rot=(-25, s * -12, 0), color="#ffc20e")

head_c = (0, -0.022, 0.082)
head = sphere("head", r=0.031, at=head_c, color=YELLOW)
color(head, YELLOW, rough=0.35)

# Beak: upper and lower halves, half buried in the face
sphere("beak_top", r=0.016, at=(0, -0.05, 0.078), scale=(1.15, 1.35, 0.42), color=ORANGE)
sphere("beak_low", r=0.013, at=(0, -0.047, 0.0715), scale=(1.0, 1.25, 0.38), color="#f07810")

for side, s in (("L", -1), ("R", 1)):
    sphere(f"eye_{side}", r=0.0055, at=on(head_c, 0.029, (s * 0.5, -0.75, 0.42)), color="#111111")
    sphere(f"glint_{side}", r=0.0018, at=on(head_c, 0.0335, (s * 0.46, -0.82, 0.52)), color="#ffffff")

ground()
