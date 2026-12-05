# 23 Donut - a ring doughnut with pink icing on top and scattered sprinkles
# Real size: 0.1 x 0.1 x 0.03 m
# Teaches: torus(scale=) to flatten it, a second slightly fatter torus cut() by a box to keep only the
#          top (icing), points on a torus surface with cos/sin, random scatter with a fixed random.seed
# Parts plan:
#   part        | maker                          | size                   | centre           | colour
#   dough       | torus, z scale 0.85            | R 0.033, r 0.016       | 0, 0, 0          | #d9a066
#   icing       | torus r 0.0175, box cut below  | upper half of dough    | 0, 0, 0          | #ff9ccf
#   drip_1..7   | squashed spheres on the edge   | r ~0.004               | icing outer edge | #ff9ccf
#   sprinkle_NN | cylinder r 0.0011, l 0.006     | 70 of them             | on the icing     | 5 colours
# Steps: 1) dough torus, flattened a little 2) icing = fatter torus, same flattening, box cutter
#   removes everything below z = 0.001, so it covers the top half and the dough shows below 3) a few drips
#   on the outer edge so the icing line isn't a perfect circle 4) sprinkles: random angle round the
#   ring (a) and up the tube (b), lying flat with a random turn. Review of run 1: icing hid almost
#   all the dough -> cut at the middle instead of below it; drips were round balls stuck on the
#   outside -> thin (local x scale 0.45), long, and sunk into the side; sprinkles on the steep
#   outer slope stuck out sideways -> only the top part of the tube (b 50-140) and half sunk.

reset()
random.seed(3)                       # same sprinkles every run
R, r, SQ = 0.033, 0.016, 0.85        # ring radius, tube radius, vertical squash

dough = torus("dough", R=R, r=r, scale=(1, 1, SQ), color="#d9a066")
color(dough, "#d9a066", rough=0.8)

ri = r + 0.0015                      # icing tube: a bit fatter than the dough
icing = torus("icing", R=R, r=ri, scale=(1, 1, SQ))
cut(icing, box("icing_cut", (0.2, 0.2, 0.05), at=(0, 0, -0.025 + 0.001)))   # keep z > 0.001
color(icing, "#ff9ccf", rough=0.25)

# Drips: little blobs hanging just below the icing edge on the outside
for k in range(7):
    a = math.radians(k * 360 / 7 + random.uniform(-15, 15))
    d = R + ri * 0.93                # just inside the outer surface, so the drip hugs the side
    sphere(f"drip_{k + 1}", r=0.0045, at=(d * math.cos(a), d * math.sin(a), -0.0025),
           scale=(0.45, 0.9, 1.5), rot=(0, 0, math.degrees(a)), color="#ff9ccf")   # local x = outwards

# Sprinkles: on the icing surface, top part of the tube only (b from 50 to 140 degrees)
COLS = ["#ffffff", "#ffd23f", "#3fa7ff", "#5ed16a", "#ff8a2a"]
for k in range(70):
    a = random.uniform(0, 2 * math.pi)            # around the ring
    b = math.radians(random.uniform(50, 140))     # up and over the tube (0 = outer side)
    d = R + ri * math.cos(b)
    at = (d * math.cos(a), d * math.sin(a), (ri - 0.0004) * math.sin(b) * SQ)   # half sunk in
    cylinder(f"sprinkle_{k:02d}", r=0.0011, h=0.006, at=at, rot=(90, 0, random.uniform(0, 180)),
             verts=8, color=random.choice(COLS))

ground()
