# Examples

Every example is a complete script that was built, previewed and checked. Read the one or two closest to
your object (read_file the .py; the .png is its preview), then write yours in the same style.

| file | what | teaches |
|------|------|---------|
| `01-mug.py` | a glazed coffee mug with a C-shaped handle | lathe with an inner wall for a hollow cup; tube handle whose ends stop inside the wall |
| `02-wine-bottle.py` | a Bordeaux-style green glass bottle with a paper label and a cork | lathe profile built point by point (punt, body, smooth shoulder from a cosine curve, neck, lip), hollow glass with an inner wall, a label band slightly bigger than the body, a cork |
| `03-table.py` | a wooden dining table for six with tapered legs and an apron under the top | stacking parts by their centres (top.z = leg height + top/2); tapered square legs (a 4-sided cylinder turned 45 degrees); apply() then mirror() to get 4 legs from 1; apron rails that run INTO the legs so nothing floats; small bevels on every edge |
| `04-chair.py` | a wooden dining chair with a slatted back | front faces -Y, so the back is at +Y; back legs run up past the seat to hold the back; array() for evenly spaced back slats; apply() + mirror() for leg pairs; rails buried in legs |
| `05-sofa.py` | a three-seat fabric sofa with soft cushions on short wooden legs | big bevels on boxes for upholstered shapes; bevel + smooth() for soft cushions; leaning back cushions with rot; array() for a row of identical cushions; apply + mirror legs |
| `06-bookshelf.py` | an oak bookcase with five shelves of books in mixed sizes and colours | a frame of boards (sides, top, bottom, plinth, back); array() for evenly spaced shelves; filling rows with random books (random.seed fixed so every run is the same); a stack of books lying down; one shared material per colour (color(..., name=...)) |
| `07-desk-lamp.py` | a desk lamp with a weighted round base, a bent chrome arm and a tilted shade | lathe for a base; tube() through points for a bent arm; a hollow cone shade from a lathe profile that goes down the inside and up the outside; tilting a part with rot and working out where its top ends up (sin/cos) so it meets the arm; a bulb inside the shade |
| `08-barrel.py` | an oak wine barrel with a bulging belly, iron hoops and a bung | lathe profile from a formula (parabola bulge); recessed ends with a rim (the staves stand past the head); flat shading on few segments so every face reads as a wooden stave; torus hoops sized to the profile at their height, flattened with scale() |
| `09-sword.py` | a straight one-handed arming sword, standing point up | extrude() of a pointed outline, a fuller groove with cut(), wrapped grip with torus + array() |
| `10-key.py` | a brass house (pin-tumbler) key, standing on its edge, bow on the left | building an outline in code (an arc from a loop + a row of teeth), extrude(), cut() a hole and grooves |
| `11-crate.py` | a wooden shipping crate with framed, braced sides and steel corner caps | building ONE side, then repeating it on all 4 sides with a loop that spins positions (turn) and parts (rot) about Z; plank rows with array(), intersect() to trim, bevels |
| `12-rocket.py` | a retro toy rocket standing on three fins | lathe() for body, nose and a hollow nozzle bell; extrude() a fin outline offset from the axis and spin copies with rot (fins round the body); a round window (torus + disc) |
| `13-low-poly-car.py` | a small two-door coupe, pointing along +X | extrude() a side outline across the car's width (view="front" = the car's side), wheel arches with cut(), a narrower cabin with glass, slanted windscreen boxes, 4 wheels in a loop |
| `14-house.py` | a one-storey cottage with a gable roof, front door, glazed windows and a chimney | walls as one box with cut() openings, a helper function for repeated windows, a gable from an extruded triangle (view="right"), a roof from an extruded thick chevron, a chimney |
| `15-chess-pawn.py` | a tournament (Staunton) pawn in boxwood, with a felt pad underneath | an elegant lathe() profile - drawn in millimetres then scaled to metres, a ball head made from a loop over angles, convex and concave curves in one profile |
| `16-treasure-chest.py` | a pirate chest: plank box, rounded lid, iron bands, brass corners and lock | a half cylinder (cylinder laid along X, lower half cut off with a box), bands that wrap a curved lid the same way, stacked planks over a dark core, small details on the front |
| `17-low-poly-tree.py` | a stylised game tree: faceted trunk, two branches, clustered leafy blobs | low segment counts + flat(part, 1) for the faceted low-poly look, tapered cylinders (r2), tilting a cylinder with rot and placing its centre half-way along its direction |
| `18-snowman.py` | three stacked snowballs with coal face, carrot nose, top hat, stick arms and a scarf | stacking spheres so they overlap, placing small parts ON a sphere's surface with a direction vector, a cone pointing to the front with rot=(90,0,0), tube() for twigs, torus scarf |
| `19-robot-character.py` | a boxy, friendly game robot: big head with glowing eyes and antenna, chunky body | building ONE side (left arm, left leg) where it really goes and mirror(part) for the other; bevelled boxes for a toy look; stacking parts top-to-bottom so every part touches the next |
| `20-headphones.py` | over-ear headphones: arched headband with padding, yokes, ear cups and soft cushions | tube() through points computed on an arc (math.cos/sin), a torus turned with rot=(0,90,0) to face sideways, building the left side and mirror(part) for the right |
| `21-smartphone.py` | a modern phone standing upright: screen to the front (-Y), camera bump on the back (+Y) | extrude() of a rounded-rectangle outline (big corner radius that box bevel can't give), thin layers stacked in Y (screen on the front face, bump on the back), tiny details in mm |
| `22-rubber-duck.py` | the classic yellow bath duck: round body with a perky tail, big head, orange beak | soft organic shapes from squashed spheres (scale=), union() of blobs then smooth() to soften the seam, cut() for a flat base, placing eyes on a sphere with a direction vector |
| `23-donut.py` | a ring doughnut with pink icing on top and scattered sprinkles | torus(scale=) to flatten it, a second slightly fatter torus cut() by a box to keep only the top (icing), points on a torus surface with cos/sin, random scatter with a fixed random.seed |
| `24-game-controller.py` | a gamepad lying on the table: rounded body with two grips, d-pad, 4 face | extrude(view="top") of a symmetric outline built from one half (mirrored point list), bevel() + flat() for a soft rounded slab, overlapping ellipsoids for the grips, laying out small parts on a top surface from a few centre points |

## Picture to 3D walkthroughs (../walkthroughs/)

| file | picture(s) | method |
|------|-----------|--------|
| `01-table-lamp.md` | front | A: `lathe(profile(...))`, then separate parts |
| `02-hydrant.md` | front | A with side parts clamped out of the profile, nozzles built separately |
| `03-chair.md` | front + right | C hull as a guide, then real parts (see-through gaps count) |
| `04-airplane.md` | front + right + top | C/D: parts measured from three views |
