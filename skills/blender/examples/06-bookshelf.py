# 06 Bookshelf - an oak bookcase with five shelves of books in mixed sizes and colours
# Real size: 0.8 x 0.3 x 1.8 m
# Teaches: a frame of boards (sides, top, bottom, plinth, back); array() for evenly spaced shelves;
#   filling rows with random books (random.seed fixed so every run is the same); a stack of books
#   lying down; one shared material per colour (color(..., name=...))
# Parts plan:
#   part         | maker            | size                    | centre               | colour
#   side (x2)    | box, mirror x    | 0.018, 0.3, 1.8         | +-0.391, 0, 0.9      | #c49a6c
#   top / bottom | box, bevel       | 0.764, 0.3, 0.018       | z 1.791 / 0.069      | #c49a6c
#   plinth       | box              | 0.764, 0.018, 0.06      | 0, -0.13, 0.03       | #c49a6c
#   back         | box              | 0.764, 0.006, 1.74      | 0, 0.147, 0.9        | #a77f55
#   shelf (x4)   | box + array      | 0.764, 0.28, 0.018      | z 0.413 + 0.344 each | #c49a6c
#   books        | box in a loop    | 0.02-0.045 x 0.15-0.22 x 0.18-0.30 | on each board | 7 colours
# Steps: 1) Frame: two sides, top, bottom raised on a plinth, thin back panel at +Y.
#   2) Divide the inside height into 5 equal openings; one shelf + array(4) fills them.
#   3) For each opening, add books left to right with random width/height/depth until a random
#   fill length; books stand on the board, spines 1 cm back from the front. 4) Every other
#   opening ends with a short stack of books lying flat. 5) Review: no book may be taller than its
#   opening or poke through a side; books must stand ON the boards (FRONT view). The first run
#   filled every row to 60-95%, leaving no room for a single stack, so rows now fill 50-90%.

reset()
random.seed(7)

W, D, H, T = 0.8, 0.3, 1.8, 0.018              # width, depth, height, board thickness
IN_W = W - 2 * T                               # inside width
BASE = 0.06 + T                                # top of the bottom board (on a 6 cm plinth)
GAP = (H - T - BASE - 4 * T) / 5               # height of each of the 5 openings
OAK = "#c49a6c"

side = box("side", (T, D, H), at=(W / 2 - T / 2, 0, H / 2), bevel=0.002)
apply(side)
mirror(side, "x")
top = box("top", (IN_W, D, T), at=(0, 0, H - T / 2), bevel=0.002)
bottom = box("bottom", (IN_W, D, T), at=(0, 0, BASE - T / 2), bevel=0.002)
plinth = box("plinth", (IN_W, T, 0.06), at=(0, -D / 2 + 0.02, 0.03))
shelf = box("shelf", (IN_W, D - 0.02, T), at=(0, -0.01, BASE + GAP + T / 2), bevel=0.002)
array(shelf, 4, (0, 0, GAP + T))
for part in (side, top, bottom, plinth, shelf):
    color(part, OAK, rough=0.6, name="oak")
back = box("back", (IN_W, 0.006, H - BASE + T), at=(0, D / 2 - 0.003, (H + BASE - T) / 2))
color(back, "#a77f55", rough=0.7)

COLOURS = ["#8c2f39", "#2e4a7d", "#3f6b4a", "#d8b45a", "#5a3e6b", "#e6dccb", "#2b2b2b"]

def book(name, size, at, rot=(0, 0, 0)):
    c = random.choice(COLOURS)
    color(box(name, size, at=at, rot=rot, bevel=0.0015), c, rough=0.7, name="book" + c)

for s in range(5):
    z0 = BASE + s * (GAP + T)                  # top surface of this opening's floor
    x, end = -IN_W / 2 + 0.005, -IN_W / 2 + IN_W * random.uniform(0.5, 0.9)
    n = 0
    while x < end:
        w, h, d = random.uniform(0.02, 0.045), random.uniform(0.18, 0.30), random.uniform(0.15, 0.22)
        book(f"book_{s}_{n}", (w, d, h), at=(x + w / 2, -D / 2 + 0.01 + d / 2, z0 + h / 2))
        x, n = x + w + 0.001, n + 1
    if s % 2 == 0 and IN_W / 2 - x > 0.27:     # a stack of books lying flat in the space left
        for k in range(3):
            book(f"stack_{s}_{k}", (0.22 - 0.02 * k, 0.16, 0.03),
                 at=(x + 0.14, -D / 2 + 0.1, z0 + 0.015 + 0.03 * k), rot=(0, 0, random.uniform(-6, 6)))

ground()
