# 01 Mug - a glazed coffee mug with a C-shaped handle
# Real size: 0.115 x 0.08 x 0.095 m (0.08 across the cup, the handle adds 0.035)
# Teaches: lathe with an inner wall for a hollow cup; tube handle whose ends stop inside the wall
# Parts plan:
#   part   | maker | size                  | centre              | colour
#   cup    | lathe | r 0.04, h 0.095       | 0, 0, 0.0475        | #2f6f9f glossy
#   handle | tube  | r 0.006, 0.035 out    | x 0.055, 0, 0.05    | #2f6f9f glossy
# Steps: 1) Profile goes up the outside, over a rounded rim, down the inside to a raised inner floor,
#   ending at radius 0 so the lathe closes into one solid with a real 5 mm wall.
#   2) Handle as a tube in the XZ plane on the +X side: its ends sit at x 0.038, inside the wall
#   (0.035-0.040), so they touch the cup but never show inside it.
#   3) Review: the TOP view shows the open cup with its inner floor, the handle stops at the wall.
#   The first foot edge was a hard 45-degree chamfer, so one more profile point rounds it.

reset()

R, H, WALL = 0.04, 0.095, 0.005       # outer radius, height, wall thickness
r_in = R - WALL

cup = lathe("cup", [
    (0, 0), (R - 0.004, 0), (R - 0.0012, 0.0012), (R, 0.004),   # flat base, rounded foot edge
    (R, H - 0.002), (R - 0.0015, H),             # outer wall up to a rounded rim
    (r_in + 0.0015, H), (r_in, H - 0.002),
    (r_in, 0.012), (r_in - 0.004, 0.008),        # inner wall down to a soft inner corner
    (0, 0.008),                                  # inner floor, 8 mm thick bottom
])
color(cup, "#2f6f9f", rough=0.2)

# C-shaped handle: both ends finish inside the wall, so nothing pokes into the cup
handle = tube("handle", [
    (R - 0.002, 0, 0.078), (R + 0.022, 0, 0.082), (R + 0.034, 0, 0.060),
    (R + 0.032, 0, 0.034), (R + 0.020, 0, 0.022), (R - 0.002, 0, 0.024),
], r=0.006)
color(handle, "#2f6f9f", rough=0.2, name="cup_mat")   # share the cup's glaze

ground()
