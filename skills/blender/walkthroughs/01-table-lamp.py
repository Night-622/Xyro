# Table lamp from one front picture (01-table-lamp-front.png). Walkthrough: 01-table-lamp.md
# Method A then parts: the numbers are height fractions read from the picture (and checked against
# profile()), times the chosen real height H. Final score: front 97%.
reset()
H = 0.58                                   # real height in metres; every size below is a fraction of it
brass = "#b08d57"
cylinder("base", r=0.32 / 2 * H, h=0.05 * H, at=(0, 0, 0.025 * H), bevel=0.006, color="#2b2b2e")
cone("base_step", r1=0.18 / 2 * H, r2=0.10 / 2 * H, h=0.05 * H, at=(0, 0, 0.075 * H), color=brass)
cylinder("stem", r=0.04 / 2 * H, h=0.45 * H, at=(0, 0, 0.325 * H), color=brass)
sphere("knob", r=0.077 / 2 * H, at=(0, 0, 0.34 * H), color=brass)
cylinder("socket", r=0.08 / 2 * H, h=0.025 * H, at=(0, 0, 0.555 * H), color="#3a3a3a")
lathe("shade", [(0.515 / 2 * H, 0.565 * H), (0.285 / 2 * H, 0.95 * H)], color="#2e8b80")
# a lampshade is hollow: cut a slightly smaller cone up from below (4 mm walls, closed top)
cone("shade_in", r1=0.1484, r2=0.0802, h=0.2283, at=(0, 0, 0.432))
cut("shade", "shade_in")
sphere("finial", r=0.055 / 2 * H, at=(0, 0, 0.975 * H), color=brass)
for p in ("base_step", "stem", "knob", "finial"):
    color(p, brass, rough=0.3, metal=1)
ground()
