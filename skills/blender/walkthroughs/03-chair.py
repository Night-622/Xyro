# Wooden chair from a front and a right picture (03-chair-front.png, 03-chair-right.png).
# Walkthrough: 03-chair.md. Method C (hull) only as a first guide, then method D: real parts.
# Scores stay near 50% because blender_compare counts the see-through gaps as solid (see the walkthrough);
# the DIFF shows red ONLY in those gaps, which is the sign the model is right.
reset()
wood, blue = "#7f5a3c", "#44608c"
L = 0.04                                   # leg thickness (0.044 of the 0.9 m height)
for sx in (-1, 1):
    box(f"front_leg{sx}", (L, L, 0.441), at=(sx * 0.196, -0.185, 0.2205), bevel=0.004, color=wood)
    box(f"back_post{sx}", (L, L, 0.9), at=(sx * 0.196, 0.183, 0.45), bevel=0.004, color=wood)
    box(f"side_stretcher{sx}", (0.02, 0.33, 0.03), at=(sx * 0.196, 0, 0.137), color=wood)
box("front_stretcher", (0.36, 0.02, 0.03), at=(0, -0.185, 0.196), color=wood)
box("seat", (0.45, 0.432, 0.04), at=(0, 0, 0.461), bevel=0.006, color=wood)
box("cushion", (0.405, 0.375, 0.042), at=(0, -0.015, 0.503), bevel=0.012, color=blue)
box("mid_rail", (0.36, 0.025, 0.036), at=(0, 0.183, 0.585), color=wood)
for k in (-1, 0, 1):
    box(f"slat{k}", (0.033, 0.02, 0.19), at=(k * 0.097, 0.183, 0.6975), color=wood)
box("top_rail", (0.36, 0.03, 0.095), at=(0, 0.183, 0.839), bevel=0.005, color=wood)
color("cushion", blue, rough=0.9)
ground()
