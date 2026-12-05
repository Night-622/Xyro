# Toy airplane from front, right and top pictures (04-airplane-front/right/top.png).
# Walkthrough: 04-airplane.md. Method C (hull) as a guide, then method D: parts measured from the
# three pictures (span 0.6 m sets the scale). Final scores: front 92%, right 93%, top 98%.
reset()
red, yellow, blue, dark = "#c62f2f", "#e0b64a", "#3d6fc4", "#333333"
ZC = 0.152                                 # fuselage centre height
# fuselage: lathe from the tail (z=0) to the nose; rot=(90,0,0) turns +z into -Y, so the nose faces front
prof = [(0.008, 0.0), (0.027, 0.097), (0.043, 0.248), (0.047, 0.328), (0.046, 0.399), (0.040, 0.438), (0.032, 0.46)]
lathe("fuselage", prof, at=(0, 0.248, ZC), rot=(90, 0, 0), color=red)
cone("spinner", r1=0.03, r2=0.0, h=0.04, at=(0, -0.232, ZC), rot=(90, 0, 0), color="#c0c4c8")
box("blade", (0.018, 0.007, 0.197), at=(0, -0.224, ZC), bevel=0.002, color=dark)
# wing and tailplane: outlines read from the TOP picture (u = x, v = y), extruded thin in z
wing = [(-0.3, -0.093), (0.3, -0.093), (0.3, -0.022), (0.1, -0.022), (0.06, -0.0115), (-0.06, -0.0115),
        (-0.1, -0.022), (-0.3, -0.022)]
extrude("wing", wing, 0.018, at=(0, 0, 0.138), view="top", bevel=0.003, color=yellow)
tail = [(-0.11, 0.187), (0.11, 0.187), (0.091, 0.239), (0.038, 0.252), (-0.038, 0.252), (-0.091, 0.239)]
extrude("tailplane", tail, 0.012, at=(0, 0, 0.157), view="top", color=blue)
# fin: outline read from the RIGHT picture (u = y, v = z)
extrude("fin", [(0.135, 0.16), (0.243, 0.16), (0.218, 0.30), (0.188, 0.30)], 0.012, view="right", color=blue)
for s in (-1, 1):
    tube(f"strut{s}", [(s * 0.028, -0.033, 0.124), (s * 0.07, -0.049, 0.057)], r=0.007, color="#555555")
    cylinder(f"wheel{s}", r=0.03, h=0.023, at=(s * 0.09, -0.053, 0.03), rot=(0, 90, 0), color="#222222")
color("spinner", "#c0c4c8", rough=0.3, metal=1)
ground()
