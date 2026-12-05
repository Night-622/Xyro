# Fire hydrant from one front picture (02-hydrant-front.png). Walkthrough: 02-hydrant.md
# Method A for the round body (profile + lathe), with the side nozzles taken OUT of the profile,
# then the non-round parts (nozzles, caps, nut, front outlet) as their own coloured parts.
# Needs 02-hydrant-front.png in the workspace. Final score: front 98%.
reset()
H = 0.65
red, steel = "#c62828", "#9aa0a6"
# body: the picture's profile, but the side nozzles (0.48-0.68 of H) are NOT round -> clamp to the barrel
p = profile("02-hydrant-front.png", height=H, samples=80)
barrel_r = 0.323 / 2 * H
body = [(min(r, barrel_r) if 0.48 * H < z < 0.68 * H else r, z) for r, z in p if z < 0.93 * H]
body.append((0.0, 0.93 * H))
lathe("body", body, color=red)
cylinder("nut", r=0.11 / 2 * H, h=0.07 * H, at=(0, 0, 0.965 * H), verts=6, color=steel)
# right-hand side nozzle where it really goes; mirror() makes the left one
cylinder("nozzle", r=0.11 / 2 * H, h=0.13, at=(0.115, 0, 0.58 * H), rot=(0, 90, 0), color=red)
cylinder("cap", r=0.145 / 2 * H, h=0.03, at=(0.193, 0, 0.58 * H), rot=(0, 90, 0), color=steel)
cylinder("cap_nut", r=0.05 / 2 * H, h=0.02, at=(0.218, 0, 0.58 * H), rot=(0, 90, 0), verts=6, color=steel)
for n in ("nozzle", "cap", "cap_nut"):
    mirror(n, "x")
# front (pumper) outlet along -Y: the front picture shows it as the grey disc
cylinder("pumper", r=0.058, h=0.1, at=(0, -0.12, 0.50 * H), rot=(90, 0, 0), color=red)
cylinder("pumper_cap", r=0.21 / 2 * H, h=0.03, at=(0, -0.185, 0.50 * H), rot=(90, 0, 0), color=steel)
for n in ("nut", "cap", "cap_nut", "pumper_cap"):
    color(n, steel, rough=0.35, metal=1)
ground()
