---
name: blender
description: Build proper 3D models in Blender (props, furniture, vehicles, buildings, weapons, characters, game assets) and turn pictures into 3D models. Use for any request to make, model, sculpt or change a 3D object, a .blend/.glb/.fbx/.obj file, or to "make this picture in 3D".
---

# Building 3D models in Blender

You build models by writing short Python scripts that use **xb**, Xyro's Blender kit (already loaded
in every script, no imports needed). Tools:

| Tool | What it does |
|------|--------------|
| `blender(script or script_file, file)` | Runs the script in Blender, saves the `.blend`, and sends back a **4-view preview picture** (FRONT, RIGHT, TOP, 3/4) plus every part's size. |
| `blender_compare(reference, file, view)` | Scores the model against a picture of the real object from one side (0-100%), says what is too wide / too narrow / missing where, and sends a REFERENCE / YOURS / DIFF picture. |
| `inspect_3d(path)` | Sizes and face counts of any 3D file. |
| `generate_3d(image)` | Rough automatic mesh from one photo (blobby, for organic shapes only, when a rough result is OK). |

Before your first script, read 1-2 examples close to your object from `examples/` (list below), and copy
their style.

## The loop: plan, build, LOOK, fix (every time)

1. **Understand.** What is it, how big is it in real life (metres), which 4-15 main parts, which colours.
   Write a parts table first:

   | part | maker | size (x, y, z) m | centre (x, y, z) m | colour |
   |------|-------|------------------|--------------------|--------|
   | seat | box, bevel 0.01 | 0.45, 0.45, 0.05 | 0, 0, 0.45 | #8b5a2b |

2. **Block out.** One script, `reset()` first, every part as a simple shape at the right size and place.
   Run it.
3. **LOOK at the preview after EVERY run** and write three lines before doing anything else:
   - *Matches:* what is already right.
   - *Wrong:* proportions, missing parts, floating or buried parts, wrong colour, ugly edges. Check all four
     views, and the sizes in the report against your table.
   - *Next fix:* the one or two biggest problems.
4. **Refine** one or two things per run: get proportions right first, then the shape of each part, then
   bevels and smoothing, then small details (rims, handles, buttons, seams) last.
5. **From a picture:** give the picture once with `blender(..., compare=["pic.png front"])`. From then on
   every run scores itself against it (see "Picture to 3D").
6. **Finish:** `ground()` so it stands on z = 0, `export("3d/name.glb")` if a game or other app needs it, then
   tell the owner the file paths and what you built. Don't call it done before a preview you have checked.

If the same problem survives 3 runs, **change method** (for example, swap boxes for `extrude(outline)`, or
a hand-made profile for `profile(picture)`). Don't keep nudging numbers.

## No height maths: let the kit place things

Getting z positions wrong is the most common mistake. Don't add up heights by hand:
```python
reset()
lathe("dish", [(0, 0), (0.07, 0), (0.075, 0.015), (0.07, 0.02), (0, 0.02)], color="#b8bcc2")
cylinder("candle", r=0.025, h=0.15, color="#f4ecd8")                # any height is fine here
cylinder("wick", r=0.0015, h=0.012, color="#222222")
sphere("flame", 0.012, scale=(1, 1, 2), color="#ffb000")
stack(["dish", "candle", "wick"])               # each sits on the one before; the first is on the floor
on_top("flame", "wick", sink=0.004)             # one part on another (sink = push in a little)
fit(height=0.20)                                # finally scale the WHOLE model to its real height
```
- `stack([...])`, `on_top(part, below, gap=, sink=)`, `fit(height=)`, `top_of(part)`, `bottom_of(part)`.
- The report under every preview gives each part's size and centre, and a **WARNING** when a part floats
  (touches nothing). Fix every warning before anything else.
- Round things with several sections (a cone with a band, a bottle with a neck): ONE `lathe` with absolute
  z values in the profile beats stacking separate cones.

## Script rules (these prevent most errors)

- **Every script is a full rebuild**: start with `reset()`, build every part, end. For anything over ~30
  lines, keep the script in a file: `write_file("3d/chair.py", ...)`, then
  `blender(script_file="3d/chair.py", file="3d/chair.blend")`, and change it with `edit_file`.
- **Metres. Z is up. The front faces -Y.** The floor is z = 0, so a part of height h standing on the
  floor has its centre at z = h/2.
- **Positions are centres.** `box("top", (1.2, 0.6, 0.04), at=(0, 0, 0.73))` spans x -0.6..0.6 and
  z 0.71..0.75. To stack B on A: `B.z = A.z + A.h/2 + B.h/2`.
- **Rotations are degrees.** `cylinder` and `cone` stand along Z. `rot=(90, 0, 0)` lays one along Y (car
  wheels when the car points along X); `rot=(0, 90, 0)` lays it along X.
- **Every part has its own name.** Building the same name again replaces that part.
- **No imports needed**: xb, `math`, `random` and `Vector` are there. Don't use `open()`, `os`, `bpy.ops.wm`
  or file paths of your own; save and export only with `save()` and `export()` (those scripts would need
  the owner's OK).
- **Tapered or square legs**: `cylinder(..., verts=4, r2=thinner, rot=(0, 0, 45))` (r is the corner radius = half the side x 1.414).
- **The preview's light darkens strong colours** (pure yellow looks olive): pick the colour from the picture, then trust the hex, not the preview.
- **Check the back**: `blender(..., views=["back", "left", "top", "persp"])` when parts sit on the rear (+Y).
- **Metal** (`metal=1`) shows slightly darker in the preview than in real renders; judge metal parts by shape.
- **Keep it light**: segments 64 or fewer, under about 200 parts, under about 20 booleans.
- When a run fails, the error names the line. Fix that line; the last good `.blend` is unchanged.

## The xb kit

All makers take `name` first and return the object. `at` = centre, `rot` = degrees, `color` = `"#rrggbb"`.

| Call | Makes |
|------|-------|
| `box(name, size=(x,y,z), at, rot, bevel=0, color)` | Box; `bevel` rounds the edges (metres). |
| `cylinder(name, r, h, at, rot, verts=48, r2=None, bevel=0, color)` | Upright cylinder; `r2` = top radius. |
| `cone(name, r1, r2, h, at, rot, color)` | Cone or frustum. |
| `sphere(name, r, at, scale=(1,1,1), rot, color)` | Sphere; `scale` squashes it (eggs, heads, cushions). |
| `torus(name, R, r, at, rot, scale=(1,1,1), color)` | Ring lying flat; `rot=(90,0,0)` stands it up facing front; `scale=(1,1,0.4)` flattens it into a band (barrel hoops). |
| `lathe(name, profile, at, rot, segments=64, smooth=True, color)` | Spins `[(radius, z), ...]` (bottom to top) around Z: bottles, vases, cups, lamps, pawns, rockets, bowls. Radius 0 closes an end. |
| `extrude(name, outline, depth, at, view="front", bevel=0, color)` | Flat outline `[(u, v), ...]` made solid: blades, keys, signs, logos, leaves, fins, car sides. front: u=x, v=z; right: u=y, v=z; top: u=x, v=y. |
| `tube(name, points, r, at, closed=False, color)` | Round tube through 3D points: handles, pipes, frames, cables, bent legs. |
| `from_picture(name, picture, height, kind="auto", side=None)` | **The whole model from a picture** (plus a side picture if you have one), in coloured parts: round, flat or carved. Start here. |
| `hull_from_views(name, front=pic, side=pic, top=pic, height, color)` | Solid that matches 2-3 straight-on pictures (the blueprint method). |
| `outline(picture, height=1.0 or width=...)` | The picture's silhouette as an outline for `extrude`, in metres. |
| `profile(picture, height=1.0)` | A round object's half-widths for `lathe`, from its side picture. |
| `bevel(part, width=0.02)` / `smooth(part, levels=2)` / `flat(part, angle=30)` | Round edges / soft subdivided shape / smooth shading with crisp corners. |
| `mirror(part, "x")` | Mirror across the model's centre line x = 0 (build the left leg where it goes, get the right one). `"xy"` gives four (table legs). |
| `array(part, count, offset=(dx,dy,dz))` | Copies in a row: shelves, steps, planks, fence posts. |
| `radial(part, count, axis="z", center)` | Copies around a circle: fins, spokes, petals, chair legs. |
| `solidify(part, thickness)` | Gives a thin surface real thickness. |
| `cut(a, b)` / `union(a, b)` / `intersect(a, b)` | Booleans (holes, windows, hollows, grooves); b is removed. |
| `join([parts], name)` | One object from several (keeps colours). |
| `color(part, "#hex", rough=0.5, metal=0)` | Paint: rough 0 = glossy, 1 = matte; metal 1 for metals. |
| `make_round(part)` / `make_square(part)` | Swap a piece for a cylinder / box of the same size, colour and place. |
| `move(part, at)` / `rotate(part, rot)` / `scale(part, s)` / `duplicate(part, name, at)` | Placing. |
| `get(name)` / `parts()` / `delete(part)` / `size_of(part)` / `report()` | Finding and measuring. |
| `ground()` / `save(path)` / `export(path)` | Stand it on z = 0 / save .blend / export .glb .gltf .fbx .obj .stl. |

## Which maker for which shape

- **Boxy** (furniture, buildings, crates, electronics, robots): `box` with `bevel`.
- **Round and symmetric** (bottles, cups, vases, lamps, bowls, chess pieces, rockets): `lathe`.
- **Flat with a telling outline** (swords, keys, logos, signs, leaves, fins, a car's side): `extrude`.
- **Bent round bars** (handles, pipes, frames, cables, headphone bands): `tube`, or `torus` for rings.
- **Soft and organic** (characters, animals, cushions, rocks, clouds): `sphere(scale=...)`, boxes plus
  `smooth()`, overlapping blobs.
- **Holes, windows, hollows, grooves**: `cut`. **Repeats**: `array`, `radial`, `mirror`.

## What makes a model "proper"

- **Real proportions.** Typical sizes: door 2.0 x 0.9 m; table 0.75 m tall; chair seat 0.45 m high, back
  0.9 m; sofa 0.85 m tall, 2 m wide; mug 0.1 m tall, 0.08 wide; wine bottle 0.3 m; car 4.5 x 1.8 x 1.5 m,
  wheels 0.65 m across; house storey 2.7 m; person 1.75 m; sword 1 m; phone 0.15 x 0.075 x 0.008 m.
- **Bevel hard edges** (about 1-3% of the part size). Nothing real has razor-sharp edges.
- **Parts touch.** Legs reach the floor and the top, handles meet the body, and nothing floats. Check the
  FRONT and RIGHT views.
- **No paper-thin walls.** Use real thickness (`solidify`, or lathe an inner wall).
- **Hollow things are hollow**: cups, bowls, boxes with open tops, lampshades.
- **A colour per material**: wood `#8b5a2b` rough 0.6; steel `#b8bcc2` metal 1 rough 0.3; plastic rough 0.4;
  fabric rough 0.9; glass `#cfe8ef` rough 0.05.
- **Detail where the eye goes**, simple elsewhere. Symmetric things are built half-way, then `mirror`ed.

## Picture to 3D

### 1. Read the picture first (write this down before any script)
- **Which view is it?** Straight front, straight side, top, or a 3/4 photo? `blender_compare`, `outline`
  and `profile` need straight views. For a 3/4 photo, measure by eye and compare it with the 3/4 tile of
  the preview.
- **Background**: plain or transparent works. With a busy background, the outline tools can fail; then
  work by eye.
- **Measure in heights.** Call the object's height 1. Write its width as a fraction of that, and for each
  part its top, bottom, left and right as fractions too (for example, "lid: from 0.85 to 1.0 high, 0.6
  wide"). Pick a real height (ask the owner or use typical sizes), then multiply everything by it.
- **Colours**: one hex per part.

### 2. Pick the method
- **A. Start with `from_picture` for any SOLID object (round or flat).** One line builds the whole model
  from the picture in proper coloured parts:
  ```python
  reset()
  from_picture("cone", "pics/cone-front.png", height=0.70)                        # round or flat, decided for you
  from_picture("hydrant", "pics/h-front.png", height=0.8, side="pics/h-right.png") # side picture: even better
  ```
  - Round things (bottles, cones, vases, lamps, trophies, hydrants): the body is spun from the picture and
    split into one part per colour band; handles and nozzles become their own pieces.
  - Flat things (signs, keys, logos, blades): the outline made solid, other colours as raised pieces.
  - Give the side picture whenever you have one (`side=`): it decides round vs carved for you and is
    nearly always more accurate.
  - It usually scores 90-99% at once. **Then refine it, never rebuild it from scratch.** Keep the
    from_picture line and add fixes BELOW it, one or two per run:
    - `make_square("trophy_0")`: a piece that should be a box (a square base); `make_round("stool_0")`: a
      piece that should be round (a seat, a tube); same size, colour and place.
    - `delete("sign_1")` then your own better part; `color("cone_2", "#f2f2f2")` for a wrong colour.
    - Don't add parts the picture already shows: from_picture made them.
  - Each run keeps the best-scoring script (`3d/<name>-best.py`). If a change makes the score clearly
    worse, the tool says so: go back to that script and try a smaller change.
  - With only a front picture, a side part with no hole (a nozzle) can't be told from a round rim: check
    the TOP and 3/4 tiles. A `side=` picture fixes this.
  - Force the choice with `kind="round"` or `kind="flat"`.
- **B. By hand from the picture's shape**: `lathe("vase", profile("vase.png", height=0.34))` for a round
  part, `extrude("key", outline("key.png", height=0.06), 0.004)` for a flat one. Use these when you build a
  model from separate parts and want one part to follow the picture exactly.
- **C. Open frames and non-round things with a side picture** (chairs, stools, ladders, shelves, a sign on a
  pole, a car): `from_picture("chair", "pics/chair-front.png", height=0.9, side="pics/chair-right.png")`
  carves the model from both pictures, keeping what you can see through, and splits it into a part per
  colour band. With only ONE picture of an open frame, build real parts (legs, rails, seat) measured from
  it, and compare: see-through gaps count.
- **D. Anything else** (a 3/4 photo, many parts): build from parts using your measurements. Check with
  compare if you have any straight view, and by eye otherwise.
- **E. Animals, statues and other complex organic shapes from one photo**: `generate_3d(image)` gives a
  rough mesh. Only use it if the owner is fine with rough.

### 3. Compare after every change
Run `blender(script_file=..., file="3d/name.blend", compare=["pic.png front", "pic-side.png right"])` once.
The pictures are remembered for that file, so every later `blender` run shows a score, notes and a
REFERENCE / YOURS / DIFF picture for each one. (`blender_compare(reference, file, view)` checks just one.)
- **90% or more**: excellent. **80-90%**: close, fix the notes. **Below 80%**: rebuild the parts named in
  the notes.
- Fix in this order: the proportions note, then MISSING / EXTRA areas, then the widths at each height.
- Compare every view you have a picture of. Stop at about 8 rounds and tell the owner what is still off.

### 4. Beyond the outline
A matching outline isn't the whole job. Look at the reference next to your preview and check colours,
separate parts (a wheel is its own black part, not a bump on the body), and visible details such as rims,
seams, buttons and windows.

## Examples

`examples/INDEX.md` lists every example with the technique it teaches. Each `NN-name.py` is a complete,
checked script, and `NN-name.png` is its preview. Read the closest one or two before you start. The
`walkthroughs/` folder shows full picture-to-3D sessions, round by round, with scores.
