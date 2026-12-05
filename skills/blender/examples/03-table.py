# 03 Table - a wooden dining table for six with tapered legs and an apron under the top
# Real size: 1.6 x 0.9 x 0.75 m
# Teaches: stacking parts by their centres (top.z = leg height + top/2); tapered square legs
#   (a 4-sided cylinder turned 45 degrees); apply() then mirror() to get 4 legs from 1;
#   apron rails that run INTO the legs so nothing floats; small bevels on every edge
# Parts plan:
#   part       | maker             | size                    | centre                | colour
#   top        | box, bevel 0.008  | 1.6, 0.9, 0.04          | 0, 0, 0.73            | #8b5a2b
#   leg (x4)   | cylinder verts=4  | 0.06 -> 0.04 sq, 0.71   | +-0.71, +-0.36, 0.355 | #6e4423
#   apron_long | box (x2, mirror)  | 1.40, 0.022, 0.10       | 0, +-0.375, 0.655     | #6e4423
#   apron_end  | box (x2, mirror)  | 0.022, 0.70, 0.10       | +-0.725, 0, 0.655     | #6e4423
# Steps: 1) Top first: 4 cm thick, its underside at 0.71, so the legs are 0.71 tall.
#   2) One leg at the front-right corner, 6 cm in from both edges, tapering to 4 cm at the foot.
#   apply() bakes its position into the mesh so mirror("xy") copies it to the other 3 corners
#   (mirror works around the part's origin, which is at its centre until you apply).
#   3) Aprons 10 cm deep just under the top, set 5 mm in from the legs' outer faces, ends buried
#   in the legs. 4) Review: legs touch the floor and the top, aprons meet the legs in FRONT and RIGHT.

reset()

L, W, H, T = 1.6, 0.9, 0.75, 0.04            # length, width, height, top thickness
LEG_H = H - T                                # legs stop under the top
lx, ly = L / 2 - 0.09, W / 2 - 0.09          # leg centres: 6 cm in from the edges + half a leg

top = box("top", (L, W, T), at=(0, 0, H - T / 2), bevel=0.008)
color(top, "#8b5a2b", rough=0.6)

# Tapered square leg: a 4-sided cylinder, radius = half the side * 1.414 (corner distance)
leg = cylinder("leg", r=0.02 * 1.414, r2=0.03 * 1.414, h=LEG_H, at=(lx, ly, LEG_H / 2),
               rot=(0, 0, 45), verts=4, bevel=0.004)
color(leg, "#6e4423", rough=0.6, name="frame")
apply(leg)                 # origin back to the world centre ...
mirror(leg, "xy")          # ... so mirroring gives all four corners

ay = ly + 0.03 - 0.005 - 0.011               # apron set 5 mm in from the legs' outer face
ax = lx + 0.03 - 0.005 - 0.011
apron_long = box("apron_long", (2 * lx - 0.02, 0.022, 0.10), at=(0, ay, LEG_H - 0.05), bevel=0.003)
apron_end = box("apron_end", (0.022, 2 * ly - 0.02, 0.10), at=(ax, 0, LEG_H - 0.05), bevel=0.003)
for part in (apron_long, apron_end):
    color(part, "#6e4423", rough=0.6, name="frame")
apply(apron_long)
mirror(apron_long, "y")
apply(apron_end)
mirror(apron_end, "x")

ground()
