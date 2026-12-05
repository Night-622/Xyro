# 15 Chess pawn - a tournament (Staunton) pawn in boxwood, with a felt pad underneath
# Real size: 0.029 x 0.029 x 0.0475 m
# Teaches: an elegant lathe() profile - drawn in millimetres then scaled to metres, a ball head made
#          from a loop over angles, convex and concave curves in one profile
# Parts plan:
#   part | maker    | size              | centre        | colour
#   pawn | lathe    | r 0.0145, h 0.0465| 0, 0, 0.0245  | boxwood #f0d49c
#   felt | cylinder | r 0.0135, h 0.001 | 0, 0, 0.0005  | green felt #2e5e3a
# Steps: 1) sketch the side as (radius, height) in mm, bottom to top: a stepped base, a rounded bead, a
#   concave sweep up to a slim stem, a collar disc, a short neck, then the ball head.
#   2) the ball: points round a circle (centre z 39 mm, radius 8.5 mm) from just under its widest
#   point to the top, so it meets the neck cleanly. 3) multiply by 0.001 and lathe it.
#   4) review: the base had a razor-sharp bottom edge, so a 0.5 mm chamfer point was added; the
#   wood read grey, so the colour was warmed to #f0d49c.

reset()

# Side profile in millimetres: (radius, z) from the bottom up.
mm = [(0, 1), (14, 1), (14.5, 1.6), (14.5, 3), (13.8, 4.2), (12.4, 4.9), (12.2, 5.6), (12.9, 6.7),
      (12.7, 7.9), (11.5, 9),                                   # base: steps and a rounded bead
      (10, 10.5), (8.5, 13), (7.2, 16), (6.2, 19.5), (5.5, 23), (5.2, 26),   # concave sweep to the stem
      (7.6, 26.6), (8.4, 27.6), (8.4, 28.6), (7.6, 29.6),                    # collar disc
      (5.2, 30.3), (5.0, 31.5)]                       # neck
R, zc = 8.5, 39.0                                     # ball head: radius and centre height
mm += [(R * math.cos(math.radians(a)), zc + R * math.sin(math.radians(a))) for a in range(-50, 90, 10)]
mm += [(0, zc + R)]

pawn = lathe("pawn", [(r * 0.001, z * 0.001) for r, z in mm], segments=64)
color(pawn, "#f0d49c", rough=0.35)

cylinder("felt", r=0.0135, h=0.001, at=(0, 0, 0.0005), color="#2e5e3a")   # felt pad under the base

ground()
