# 01 Table lamp: one front picture, method A then parts

## The picture
`01-table-lamp-front.png`: a straight FRONT view, plain white background. A round lamp: black base,
brass stem with a ball, dark socket, teal shade, small brass ball on top.

## Reading the picture
Height = 1. Width (shade bottom) = 0.52. Measured bottom to top:

| part | from - to (height) | width (of height) | colour |
|------|--------------------|-------------------|--------|
| base disc | 0 - 0.05 | 0.32 | #2b2b2e black |
| base step (cone) | 0.05 - 0.10 | 0.15 bottom, 0.10 top | #b08d57 brass |
| stem | 0.10 - 0.55 | 0.035 | brass |
| knob (ball) | centre 0.34 | 0.077 | brass |
| socket | 0.55 - 0.57 | 0.08 | #3a3a3a |
| shade | 0.565 - 0.95 | 0.525 bottom, 0.29 top | #2e8b80 teal |
| finial (ball) | 0.95 - 1.0 | 0.05 | brass |

Real height: a table lamp is about 0.5-0.6 m, so **H = 0.58 m**. Every size = fraction x H
(a radius = width / 2 x H).

## Method
Round object, side view: **A**. First `lathe(profile(...))` to get the shape numbers, then build it
again as separate coloured parts.

## Round 1: profile + lathe
```python
lathe("lamp", profile("01-table-lamp-front.png", height=0.58), color="#2e8b80")
```
- Score: **front 94%** (the picture label says 95%: it rounds differently).
- Notes: "At 95%: too wide (0.04 vs 0.03)".
- LOOK: one teal piece. The shade's underside is a slanted cone (the profile jumps from stem to shade
  over one sample), and the knob and finial came out as pointy diamonds (40 samples are too few for
  small balls).
- Decision: the outline is right, but it isn't a proper model. Use the printed profile numbers to check
  the table, then build 7 parts.

## Round 2: separate parts from the table
```python
cylinder("base", r=0.32 / 2 * H, h=0.05 * H, at=(0, 0, 0.025 * H), bevel=0.006, color="#2b2b2e")
cone("base_step", r1=0.15 / 2 * H, r2=0.10 / 2 * H, h=0.05 * H, at=(0, 0, 0.075 * H), color=brass)
cylinder("stem", r=0.035 / 2 * H, h=0.45 * H, at=(0, 0, 0.325 * H), color=brass)
lathe("shade", [(0.525 / 2 * H, 0.565 * H), (0.29 / 2 * H, 0.95 * H)], color="#2e8b80")
```
- Score: **front 97%**.
- Notes: stem too narrow at 20% and 50% (0.03 vs 0.04); "At 95%: yours is missing (0.02 vs 0.03)".
  The finial is there, just smaller: "missing" can mean "much too thin".
- LOOK: thin red lines down both sides of the stem and on the base step. The shade is solid.
- Decision: stem width 0.04, base step 0.16 at the bottom, a bigger finial, make the shade hollow
  (`cut`), brass `metal=1`.

## Round 3: widths, hollow shade, metal
```python
cone("shade_in", r1=0.1513, r2=0.0816, h=0.2283, at=(0, 0, 0.432))
cut("shade", "shade_in")                       # 4 mm walls, closed top
```
- Score: **front 97%**.
- Notes: "At 95%: too wide (width 0.29 vs picture 0.03)".
- LOOK: the DIFF shows nothing at the top. The finial sat a little lower, so the 95% line now crossed
  the top edge of the shade, a 1-2 mm difference. One huge width number right at a part's edge is a
  boundary hit, not a real fault. (The compare now checks nearby rows before reporting a width, so
  these are rare; the DIFF picture is still the judge.) What the DIFF does show: thin blue lines along both shade sides
  (widths 0.473 vs 0.467, 0.387 vs 0.377, so 2% too wide) and red at the base step's bottom corners.
- Decision: shade 2% narrower, base step 0.18 at the bottom, finial centre back up to 0.975.

## Round 4: small corrections
- Score: **front 97%**. Notes: none. All widths within 0.01.
- LOOK: only hairlines left in the DIFF; the preview shows 7 parts in the right colours.
- Decision: done.

## Final script
[01-table-lamp.py](01-table-lamp.py). Final compare: `01-table-lamp-final-front.png`.

## What to learn from this
- `lathe(profile())` gives the outline at once, but as one grey piece with soft, wrong small details.
  Use it for the numbers, then build real parts.
- Write the parts table with fractions first: the parts version scored higher than the profile.
- A width note with a huge mismatch at 95% or 5% often just means a part's edge sits on that line.
  Check the DIFF before you change anything.
- Fix what the DIFF shows (thin red or blue strips along an edge), not just the notes.
- The outline can't show hollowness. Make shades, cups and bowls hollow yourself with `cut`.
