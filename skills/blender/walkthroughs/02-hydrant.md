# 02 Fire hydrant: round body plus side parts, one front picture

## The picture
`02-hydrant-front.png`: straight FRONT view, plain light grey-blue background. Red hydrant: wide foot
flange, tall barrel, collar, dome, grey nut on top, a side nozzle with a grey cap on each side, and a
big grey disc on the front (the front outlet, seen end-on).

## Reading the picture
Height = 1. Overall width (cap tip to cap tip) = 0.70.

| part | from - to (height) | width (of height) | colour |
|------|--------------------|-------------------|--------|
| foot flange | 0 - 0.06 | 0.46 | #c62828 red |
| foot ring | 0.06 - 0.12 | 0.37 | red |
| barrel | 0.12 - 0.77 | 0.32 | red |
| collar | 0.76 - 0.81 | 0.40 | red |
| dome | 0.81 - 0.93 | 0.34 at its base | red |
| nut | 0.93 - 1.0 | 0.09 (flat sides: a hex nut) | #9aa0a6 steel |
| side nozzles | centre 0.58, 0.11 tall | caps end at x = +-0.32 | red, steel caps 0.145 tall |
| front outlet cap | centre 0.50 | disc 0.21 | steel |

Real height: a hydrant is about 0.6-0.8 m, so **H = 0.65 m**. The front picture can't show how far
the front outlet sticks out: guess about 0.08 m past the barrel.

## Method
**A** for the round body (`profile` + `lathe`), then the non-round parts as their own parts.

## Round 1: profile of the whole picture
```python
lathe("body", profile("02-hydrant-front.png", height=H), color="#c62828")
```
- Score: **front 96%**. Notes: "No big differences found."
- LOOK at the preview, not just the score: the side nozzles became a flying-saucer disc all the way
  round (the TOP and 3/4 views show a huge ring). A front picture can't tell round from not round, so
  the score is high but the model is wrong.
- Decision: lathe only the truly round body. Clamp the profile to the barrel radius where the nozzles
  are, and build the nozzles as separate parts.

## Round 2: clamped body + nozzles, caps, nut, front outlet
```python
p = profile("02-hydrant-front.png", height=H)
barrel_r = 0.323 / 2 * H
body = [(min(r, barrel_r) if 0.48 * H < z < 0.68 * H else r, z) for r, z in p if z < 0.93 * H]
body.append((0.0, 0.93 * H))
lathe("body", body, color=red)
cylinder("nozzle", r=0.11 / 2 * H, h=0.13, at=(0.115, 0, 0.58 * H), rot=(0, 90, 0), color=red)
...
for n in ("nozzle", "cap", "cap_nut"):
    mirror(n, "x")                              # right side built, left side mirrored
```
- Score: **front 97%**. Notes: "At 95%: too narrow (0.08 vs 0.10)", which is the nut.
- LOOK: both nozzles are there, the grey caps and the front disc match the picture, and the 3/4 view
  looks like a hydrant now. The DIFF has thin red at the dome shoulders.
- (Older kits: `mirror()` mirrored around the part's own middle and left only one nozzle, scoring 68%:
  the DIFF was red down one whole side and blue down the other. If you see that, build both sides in
  a loop, `for s in (-1, 1): ... at=(s * 0.115, ...)`.)
- Decision: a bigger nut, and more profile samples so the collar and dome steps come out crisp.

## Round 3: crisper profile, bigger nut
```python
p = profile("02-hydrant-front.png", height=H, samples=80)
cylinder("nut", r=0.11 / 2 * H, h=0.07 * H, at=(0, 0, 0.965 * H), verts=6, color=steel)
```
- Score: **front 98%**. Notes: none. The nut is 0.093 vs 0.10: a hexagon seen flat-on is narrower
  than its radius suggests.
- LOOK: only hairlines in the DIFF. 7 parts: red body and nozzles, steel caps, nut and front cap.
- Decision: done.

## Final script
[02-hydrant.py](02-hydrant.py) (needs `02-hydrant-front.png` in the workspace). Final compare:
`02-hydrant-final-front.png`.

## What to learn from this
- `profile()` turns EVERYTHING in the picture into a round shape. Side parts (nozzles, handles,
  spouts) must be taken out of the profile (clamp the radius over their height band) and built as
  separate parts.
- A high score from one view doesn't prove the shape: always check the TOP and 3/4 tiles of the preview.
- Build one side where it really goes and `mirror()` it. If a whole side of the DIFF is red, a part is
  missing on that side.
- Use more `samples` in `profile()` when the object has sharp steps (rims, collars).
