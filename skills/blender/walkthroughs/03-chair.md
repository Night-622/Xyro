# 03 Wooden chair: front + right pictures, an open frame (see-through gaps count)

## The pictures
`03-chair-front.png` (FRONT) and `03-chair-right.png` (RIGHT side, front of the chair on the left).
Plain warm-white background. A brown wooden chair with a blue cushion: 4 square legs (the back legs go
up as the back posts), a front stretcher low between the front legs, side stretchers, a seat, a back
with a top rail, a mid rail and 3 slats. You can see the background through the frame.

## Reading the pictures
Height = 1. Front width 0.50 (seat), depth (right view) 0.48.

| part | height (from - to) | size (fractions of height) | colour |
|------|--------------------|----------------------------|--------|
| legs / back posts | 0 - 0.49 / 0 - 1.0 | 0.044 square; centres x +-0.22, y -0.21 / +0.20 | #7f5a3c wood |
| front stretcher | 0.20 - 0.235 | between the front legs | wood |
| side stretchers | 0.14 - 0.17 | between front and back legs | wood |
| seat | 0.49 - 0.535 | 0.50 wide, 0.48 deep | wood |
| cushion | 0.535 - 0.58 | 0.45 wide, 0.40 deep | #44608c blue |
| mid rail | 0.63 - 0.67 | between the posts | wood |
| slats x3 | 0.67 - 0.88 | 0.037 wide, at x -0.108, 0, +0.108 | wood |
| top rail | 0.89 - 0.985 | between the posts | wood |

Real height: a dining chair is about 0.9 m, so **H = 0.9 m** (seat top 0.52 m: about right).

## Method
(Fastest: `from_picture(..., side=...)`, see the end. This walkthrough shows the by-hand way.)

**C** (`hull_from_views`) as a quick guide for proportions, then **D**: build the real parts.

## Round 1: hull from both pictures
```python
hull_from_views("guide", front="03-chair-front.png", side="03-chair-right.png", height=0.9, color="#8b5a2b")
```
- Scores: **front 56%, right 49%**. Notes: "EXTRA shape there" in every area (bottom-centre 145%,
  middle-centre 163%).
- LOOK: a solid brown crate. The DIFF is blue exactly where the picture shows background through the
  frame: under the seat, between the legs, between the slats. A hull can't have gaps.
- Decision: the outer size is confirmed (0.45 x 0.43 x 0.90), but this object is an open frame. Build the
  real parts from the table and delete the hull.

## Round 2: real parts
```python
for sx in (-1, 1):
    box(f"front_leg{sx}", (L, L, 0.441), at=(sx * 0.196, -0.185, 0.2205), bevel=0.004, color=wood)
    box(f"back_post{sx}", (L, L, 0.9), at=(sx * 0.196, 0.183, 0.45), bevel=0.004, color=wood)
for k in (-1, 0, 1):
    box(f"slat{k}", (0.033, 0.02, 0.19), at=(k * 0.097, 0.183, 0.6975), color=wood)
```
plus seat, cushion, stretchers, mid rail and top rail from the table.
- LOOK at the DIFF: the gaps now match. What's left is a thin red line under the side stretcher, red at
  the cushion's front corner, and the top rail's lower edge a little high.

## Round 3: only the real differences
Side stretcher a little lower and thicker, cushion further forward, top rail height 0.085 -> 0.095.
- Scores: **front 96%, right 94%**, "No big differences found."
- LOOK: the preview is the chair in the picture: open frame, blue cushion, three slats.
- Decision: done.

## Final script
[03-chair.py](03-chair.py). Final compares: `03-chair-final-front.png`, `03-chair-final-right.png`.

## What to learn from this
- See-through gaps count: the compare (and the DIFF) treat background seen through a frame as empty, so
  a solid stand-in scores low and the notes say EXTRA there.
- FASTEST start for an open frame with a front AND a side picture: one line,
  `from_picture("chair", "03-chair-front.png", height=0.9, side="03-chair-right.png")`, carves the gaps and
  colours each band; it scores 90%+ on both views in one run. Build parts by hand (as above) only to
  refine, or when there is just ONE picture.
- `hull_from_views` alone is good for checking outer size and proportions, but it has no gaps: for open
  objects (chairs, stools, ladders, shelves, railings, mug handles) use from_picture with side=, or real parts.
- Fix what the DIFF shows in red or blue, a few parts at a time, and compare again.
- Never fill real gaps or add fake panels to raise a score. A high score with a wrong preview is still a
  failure: check the preview too.
