# 21 Smartphone - a modern phone standing upright: screen to the front (-Y), camera bump on the back (+Y)
# Real size: 0.0715 x 0.011 x 0.147 m (0.0078 body + camera bump)
# Teaches: extrude() of a rounded-rectangle outline (big corner radius that box bevel can't give),
#          thin layers stacked in Y (screen on the front face, bump on the back), tiny details in mm
# Parts plan:
#   part         | maker                    | size (x, y, z)          | centre               | colour
#   body         | extrude rrect, bevel     | 0.0715, 0.0078, 0.147   | 0, 0, 0              | #8fa3b8
#   screen       | extrude rrect            | 0.067, 0.0006, 0.1425   | 0, -0.0039, 0        | #0b0d10 glossy
#   punch_hole   | cylinder rot 90 X        | r 0.0016                | 0, -0.0043, 0.066    | #000000
#   cam_bump     | extrude rrect, bevel     | 0.031, 0.0016, 0.031    | 0.016, 0.0047, 0.05  | #8fa3b8
#   lens_1..3    | cylinder + ring cylinder | r 0.0055                | on the bump          | #111 / #b8bcc2
#   flash        | cylinder                 | r 0.0022                | on the bump          | #f5f0d0
#   power, vol_* | box bevel                | 0.0012 x 0.003 x 0.016  | on the side edges    | #8fa3b8
#   usb_port     | box bevel                | 0.009, 0.003, 0.002     | bottom edge          | #111111
# Steps: 1) rrect() helper: 4 quarter circles = a rounded rectangle outline (u = x, v = z, front view)
#   2) body slab 7.8 mm thick, screen 2.2 mm smaller on every side so a thin bezel shows
#   3) back: bump at the top corner (+X is on the LEFT when you look at the back), lenses on it
#   4) buttons half-buried in the side edges, port in the bottom edge. Review of run 1: a dark body
#   hid the bezel -> lighter metal colour; port and speaker holes stuck out under the phone -> moved
#   up so they sit flush. The previews never show the back, so one test run turned every part 180
#   degrees (apply, then rotate z 180) to check the bump: lenses, rings and flash all correct.

reset()
BODY = "#8fa3b8"          # light blue-grey metal, so the black screen and its bezel read clearly
W, D, H = 0.0715, 0.0078, 0.147

def rrect(w, h, r, n=8):
    """Rounded-rectangle outline w x h with corner radius r, centred on 0."""
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (r - w / 2, h / 2 - r, 90), (r - w / 2, r - h / 2, 180), (w / 2 - r, r - h / 2, 270)):
        pts += [(cx + r * math.cos(math.radians(a0 + 90 * k / n)), cy + r * math.sin(math.radians(a0 + 90 * k / n))) for k in range(n + 1)]
    return pts

body = extrude("body", rrect(W, H, 0.010), depth=D, view="front", bevel=0.0022, color=BODY)
color(body, BODY, rough=0.35, metal=0.6)

# Front: dark glass screen just proud of the front face, front camera hole, earpiece slit
screen = extrude("screen", rrect(W - 0.0045, H - 0.0045, 0.008), depth=0.0006, at=(0, -D / 2, 0), view="front", color="#0b0d10")
color(screen, "#0b0d10", rough=0.05)
cylinder("punch_hole", r=0.0016, h=0.0004, at=(0, -D / 2 - 0.0003, 0.0655), rot=(90, 0, 0), color="#000000")

# Back: camera bump at the top, on the +X side (top-left seen from behind)
bx, bz = 0.0165, 0.0515
bump = extrude("cam_bump", rrect(0.031, 0.031, 0.008), depth=0.0016, at=(bx, D / 2 + 0.0008, bz), view="front", bevel=0.0006, color=BODY)
lens_y = D / 2 + 0.0016
for k, (dx, dz) in enumerate(((-0.0075, 0.0075), (-0.0075, -0.0075), (0.0075, 0.0075))):
    cylinder(f"lens_ring_{k + 1}", r=0.0058, h=0.0012, at=(bx + dx, lens_y + 0.0006, bz + dz), rot=(90, 0, 0), bevel=0.0003, color="#b8bcc2")
    cylinder(f"lens_{k + 1}", r=0.0042, h=0.0004, at=(bx + dx, lens_y + 0.0013, bz + dz), rot=(90, 0, 0), color="#111318")
cylinder("flash", r=0.0022, h=0.0006, at=(bx + 0.0075, lens_y + 0.0003, bz - 0.0075), rot=(90, 0, 0), color="#f5f0d0")
for p in parts():
    if p.name.startswith("lens_ring"):
        color(p, "#b8bcc2", rough=0.25, metal=1)

# Side buttons: power on the right (+X), two volume keys on the left (-X), half sunk into the edge
box("power", (0.0012, 0.003, 0.018), at=(W / 2, 0, 0.028), bevel=0.0005, color=BODY)
box("vol_up", (0.0012, 0.003, 0.012), at=(-W / 2, 0, 0.036), bevel=0.0005, color=BODY)
box("vol_down", (0.0012, 0.003, 0.012), at=(-W / 2, 0, 0.020), bevel=0.0005, color=BODY)

# Bottom edge: USB-C port and speaker holes
# (dark inserts whose bottom sits 0.1 mm below the edge: they read as holes without sticking out)
box("usb_port", (0.009, 0.0032, 0.002), at=(0, 0, -H / 2 + 0.0009), bevel=0.0012, color="#111111")
for k in range(5):
    cylinder(f"speaker_{k + 1}", r=0.0006, h=0.002, at=(0.009 + 0.0025 * k, 0, -H / 2 + 0.0009), color="#111111")

ground()
