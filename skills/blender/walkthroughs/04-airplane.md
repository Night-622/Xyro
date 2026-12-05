# 04 Toy airplane: front + right + top pictures, many thin parts

## The pictures
`04-airplane-front.png`, `04-airplane-right.png` (nose on the left), `04-airplane-top.png` (nose at the
bottom, since top view image-up = +Y = back). Plain light-blue background. Red fuselage, yellow wing,
blue tailplane and fin, grey spinner, dark 2-blade propeller, 2 struts and 2 black wheels.

## Reading the pictures
Each picture has its own scale, so convert with one known size: **span = 0.6 m** (a toy plane).
Front: span 574 px -> 0.00105 m/px, height 285 px -> **0.30 m**. Top: length 482 px -> 0.504 m. Right:
570 px = 0.504 m, height 340 px -> 0.30 m (agrees).

| part | where (m) | size (m) | colour |
|------|-----------|----------|--------|
| fuselage | centre z 0.15, nose y -0.21, tail y +0.25 | radius 0.045 max (30% back from the nose) | #c62f2f |
| spinner | nose, tip y -0.252 | radius 0.024 | #c0c4c8 metal |
| blade | y -0.228 | 0.016 x 0.007 x 0.197 | #333333 |
| wing (top outline) | y -0.093..-0.022, z 0.138 | span 0.6, 0.018 thick, root bump to -0.012 | #e0b64a |
| tailplane (top outline) | y 0.187..0.252, z 0.155 | 0.22 wide at the front, 0.06 at the back | #3d6fc4 |
| fin (right outline) | y 0.14..0.24 at the base, 0.19..0.22 at the top z 0.30 | 0.01 thick | blue |
| struts | (+-0.03, -0.033, 0.124) to (+-0.08, -0.049, 0.057) | r 0.006 | #555555 |
| wheels | x +-0.089, y -0.053, z 0.03 | r 0.03, 0.02 wide | #222222 |

## Method
**C** (`hull_from_views` with all 3 pictures) as a guide, then **D**: parts. The fuselage is `lathe`
turned on its side, and the wing, tailplane and fin are `extrude` from outlines read off the pictures.

## Round 1: hull from 3 views
- Scores: **front 88%, right 98%, top 98%**. Front notes: too narrow at 20/50/80/95%.
- LOOK: one faceted red piece; the struts and wheels are slabs, and the wings tilt a little. Sizes
  0.59 x 0.50 x 0.30 match the reading. Decision: build the parts.

## Round 2: parts
```python
prof = [(0.008, 0.0), (0.028, 0.118), (0.044, 0.248), (0.045, 0.348), (0.040, 0.418), (0.030, 0.46)]
lathe("fuselage", prof, at=(0, 0.248, ZC), rot=(90, 0, 0), color=red)     # +z becomes -Y: nose to the front
extrude("wing", wing, 0.018, at=(0, 0, 0.138), view="top", bevel=0.003, color=yellow)
extrude("fin", [(0.141, 0.16), (0.243, 0.16), (0.218, 0.30), (0.192, 0.30)], 0.01, view="right", color=blue)
```
- Scores: **front 85%, right 92%, top 97%**. Front: too narrow at 65/80/95%. Top: too narrow at 5%.
- LOOK: front DIFF has a red ring round the fuselage disc, red on both sides of the blade, and the
  struts are off. Right: red along the top of the fuselage and the fin's front edge. Top 5% (the nose):
  the spinner is too small.
- Decision: fatter fuselage near the nose, spinner r 0.03, blade 0.02 wide, struts further in,
  tailplane higher and thicker, fin's front edge forward.

## Round 3
- Scores: **front 90%, right 91%, top 94%** (top got WORSE).
- Notes: front "At 50%: too narrow (0.32 vs 0.73)", "At 35%: too narrow (0.28 vs 0.33)".
- LOOK: by mistake I also moved the tailplane's back edge to y 0.248, so the plane became 0.500 long
  instead of 0.504, and the whole top picture lined up differently. The 35% note is the struts: moved in
  too far.
- Decision: tailplane back edge to 0.252, struts out again, and lower the tailplane to fix the 50% note.

## Round 4
- Scores: **front 88%, right 93%, top 98%**.
- LOOK: the 50% note is gone, but the front DIFF now has a red line ABOVE the tailplane. The 50% line
  simply ran along the tailplane's edge; obeying that note made it worse.
- Decision: tailplane back to z 0.157, 0.012 thick. Struts a bit thicker (r 0.007).

## Round 5
- Scores: **front 89%, right 93%, top 98%**. The 50% note is back: ignore it, because the DIFF is clean there.
- LOOK: what's left is the struts and wheels (red on one side, blue on the other).
- Decision: stop guessing. Measure the strut centre at two heights and the wheel width in the front
  picture: the strut runs from x 0.028 (z 0.124) to 0.07 (z 0.057), the wheel is 0.023 wide at x 0.09,
  and the blade is 0.018.

## Round 6: measured struts and wheels
- Scores: **front 92%, right 93%, top 98%**.
- LOOK: only hairlines left. 10 parts in 6 colours, and the 3/4 view reads as a toy plane.
- Decision: done (every view 90% or more, proper parts).

## Final script
[04-airplane.py](04-airplane.py). Final compares: `04-airplane-final-front.png`, `-right.png`, `-top.png`.

## What to learn from this
- With several pictures, pick ONE real size (here the span) and convert every picture's pixels with it.
- Thin parts (struts, blades, fins) cost many points for a 1 px error. Measure them, don't guess.
- A width note that disagrees with a clean DIFF is an edge hit: trust the DIFF. (The compare now checks
  nearby rows, so these are rare.)
- Change only what the DIFF shows. Moving an outer edge (here the tail) changes the overall size and
  shifts every other comparison.
- A width note at one height can be an edge hit. If the DIFF is clean there, leave it alone.
- Use `extrude` with outlines read from the view that shows the part flat: wing and tailplane from the
  TOP, fin from the RIGHT.
