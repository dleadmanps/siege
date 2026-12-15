# A full-size counterweight trebuchet, after references/trebuchet (Urquhart-style A-frame towers
# with crossed braces, a tapered arm and a winch at the base), scaled up to a great siege engine:
# axle 11 m up, arm 19 m (15 m throwing side), twin 4.8 m treadwheels to wind it.
#
# Blender: +Y is the throwing direction (Godot -Z), Z is up, the axle runs along X.
# Exports assets/models/trebuchet.glb with separate moving parts:
#   Frame          static timber frame, trough, winch posts, trigger post, rope peg
#   Arm            origin on the axle; long end toward +Y when its rotation is 0
#     Prong        iron release prong at the arm tip (child of Arm)
#   Counterweight  origin on its hanger pin; the box hangs below it
#     Ballast      stones in the box, origin on the box floor (scaled in Z by the load)
#   Winch          axle, rope drum and both treadwheels, origin on the winch axle
#   Trigger        release lever, origin on its pivot
#   Pouch          leather sling pouch, origin at its centre
# Run: blender --background --factory-startup --python tools/build_trebuchet.py
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blend_kit import *  # noqa: E402,F403

H = 11.0          # axle height
SX = 2.6          # half the distance between the two side frames
L1, L2 = 15.0, 4.0
WINCH_Y, WINCH_Z = -7.0, 2.6
WHEEL_R, WHEEL_X = 2.4, 3.95
TRIGGER = Vector((0.0, -11.7, 1.25))


def beam(b, p0, p1, w, h, key="beam"):
    """A square timber from p0 to p1 (w across, h deep)."""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    rot = Vector((0, 1, 0)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    b.box((w, d.length, h), Matrix.Translation((p0 + p1) / 2) @ rot, key)


def taper(b, y0, s0, y1, s1, key="beam"):
    """A beam along Y whose square section shrinks from s0 at y0 to s1 at y1."""
    bm = b.bm
    vs = []
    for y, s in ((y0, s0), (y1, s1)):
        h = s / 2
        vs.append([bm.verts.new((x, y, z)) for x, z in ((-h, -h), (h, -h), (h, h), (-h, h))])
    a, c = vs
    faces = [bm.faces.new(a[::-1]), bm.faces.new(c)]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(bm.faces.new((a[i], a[j], c[j], c[i])))
    b._finish(a + c, faces, key, Matrix.Identity(4))


def ring(b, radius, x, width, segs, key, thick=0.16, depth=0.22):
    """A polygonal rim in the YZ plane at x."""
    for k in range(segs):
        a0 = 2 * math.pi * k / segs
        a1 = 2 * math.pi * (k + 1) / segs
        p0 = (x, radius * math.cos(a0), radius * math.sin(a0))
        p1 = (x, radius * math.cos(a1), radius * math.sin(a1))
        beam(b, p0, p1, width, depth, key)


def obj(builder, name, location=(0, 0, 0), parent=None):
    ob = builder.to_object(name)
    ob.location = location
    if parent is not None:
        ob.parent = parent
    return ob


fresh()

# ---------------------------------------------------------------- frame
f = Builder()


def leg_y(front, z):
    y0, y1 = (6.9, 0.5) if front else (-6.9, -0.5)
    z0, z1 = 0.7, H - 0.45
    return y0 + (y1 - y0) * (z - z0) / (z1 - z0)


for sx in (-1, 1):
    X = sx * SX
    beam(f, (X, -9.0, 0.35), (X, 9.0, 0.35), 0.7, 0.7)                 # sill
    beam(f, (X, 6.9, 0.7), (X, 0.5, H - 0.45), 0.6, 0.6)                # front leg
    beam(f, (X, -6.9, 0.7), (X, -0.5, H - 0.45), 0.6, 0.6)              # rear leg
    beam(f, (X, 0, 0.7), (X, 0, H - 0.7), 0.62, 0.62)                   # king post
    f.box((1.0, 1.6, 0.7), T(X, 0, H - 0.72), "beam")                   # bearing block
    f.box((1.05, 0.5, 0.18), T(X, 0, H - 0.28), "iron")                 # bearing strap
    for z in (4.2, 7.6):                                                # ties
        beam(f, (X, leg_y(True, z), z), (X, leg_y(False, z), z), 0.5, 0.45)
    for za, zb in ((1.4, 4.2), (4.2, 7.6)):                             # crossed braces
        for front in (True, False):
            beam(f, (X, leg_y(front, za), za), (X, 0, zb), 0.38, 0.32)
            beam(f, (X, 0, za), (X, leg_y(front, zb), zb), 0.38, 0.32)
    beam(f, (X, 0, 0.35), (X + sx * 3.6, 0, 0.35), 0.6, 0.6)            # outrigger sill
    beam(f, (X + sx * 3.3, 0, 0.6), (X + sx * 0.35, 0, 7.4), 0.45, 0.45)  # buttress
    for y in (-8.6, 8.6):
        f.box((0.9, 0.9, 0.25), T(X, y, 0.82), "iron" if y < 0 else "beam")
    # Winch posts, inside and outside the treadwheel.
    for x in (X, X + sx * 2.65):
        beam(f, (x, WINCH_Y, 0.0), (x, WINCH_Y, WINCH_Z + 0.25), 0.45, 0.45)
        beam(f, (x, WINCH_Y - 1.3, 0.0), (x, WINCH_Y, WINCH_Z - 0.6), 0.3, 0.3)
        beam(f, (x, WINCH_Y + 1.3, 0.0), (x, WINCH_Y, WINCH_Z - 0.6), 0.3, 0.3)
    beam(f, (X + sx * 2.65, WINCH_Y - 0.6, 0.2), (X + sx * 2.65, WINCH_Y + 0.6, 0.2), 0.5, 0.4)

for y in (-8.6, -4.2, 0.0, 4.2, 8.6):                                   # cross sills
    beam(f, (-SX - 0.3, y, 0.35), (SX + 0.3, y, 0.35), 0.6, 0.6)

# Trough the sling and stone are dragged along, from behind the trigger to under the axle.
f.box((1.2, 14.4, 0.12), T(0, -5.0, 0.76), "planks")
for sx in (-1, 1):
    f.box((0.12, 14.4, 0.32), T(sx * 0.6, -5.0, 0.92), "planks")
for y in (-11.0, -10.0):
    f.box((1.4, 0.5, 0.7), T(0, y, 0.35), "beam")

# Trigger post with its iron catch, and the peg the trigger rope is pulled from (well to the side).
beam(f, (0, TRIGGER.y - 0.25, 0.0), (0, TRIGGER.y - 0.25, TRIGGER.z + 0.1), 0.55, 0.55)
beam(f, (-0.6, TRIGGER.y - 0.9, 0.0), (0, TRIGGER.y - 0.25, 0.9), 0.3, 0.3)
beam(f, (0.6, TRIGGER.y - 0.9, 0.0), (0, TRIGGER.y - 0.25, 0.9), 0.3, 0.3)
f.box((0.3, 0.3, 1.3), T(7.5, TRIGGER.y, 0.55), "logs")
f.cyl(0.08, 0.5, T(7.5, TRIGGER.y, 1.0) @ RY(math.pi / 2), "iron", segs=6)

# Sighting stake in front, on the line of the trough.
f.box((0.16, 0.16, 2.2), T(0, 18.0, 1.1), "logs")
f.box((0.6, 0.04, 0.4), T(0.3, 18.0, 2.0), "cloth_red")
frame = obj(f, "Frame")

# ---------------------------------------------------------------- arm
a = Builder()
taper(a, 0.0, 1.0, L1 + 0.3, 0.42)
taper(a, 0.0, 1.0, -L2 - 0.45, 0.85)
for y, s in ((-3.6, 0.92), (-1.4, 1.06), (1.4, 1.06), (4.5, 0.95), (8.5, 0.78), (12.5, 0.6), (14.8, 0.5)):
    a.box((s, 0.16, s), T(0, y, 0), "iron")
a.cyl(0.36, 2 * SX + 1.0, RY(math.pi / 2), "logs", segs=12)        # axle
a.cyl(0.13, 3.5, T(0, -L2, 0) @ RY(math.pi / 2), "iron", segs=8)  # counterweight pin
arm = obj(a, "Arm", (0, 0, H))

p = Builder()
p.cyl(0.05, 0.9, T(0, 0.45, 0) @ RX(math.pi / 2), "iron", segs=6)
p.cyl(0.07, 0.12, T(0, 0.92, 0) @ RX(math.pi / 2), "iron", segs=6)
obj(p, "Prong", (0, L1 + 0.3, 0), arm)

# ---------------------------------------------------------------- counterweight
c = Builder()
for sx in (-1, 1):
    beam(c, (sx * 1.45, -0.0, 0.0), (sx * 1.45, 0.0, -0.75), 0.14, 0.32, "iron")
    c.box((0.3, 0.5, 0.3), T(sx * 1.45, 0, 0), "iron")
BOX, BOX_TOP, BOX_H = 3.0, -0.75, 3.1
bot = BOX_TOP - BOX_H
c.box((BOX, BOX, 0.25), T(0, 0, bot + 0.12), "planks")
for sx in (-1, 1):
    c.box((0.22, BOX, BOX_H), T(sx * (BOX / 2 - 0.11), 0, bot + BOX_H / 2), "planks")
    c.box((BOX, 0.22, BOX_H), T(0, sx * (BOX / 2 - 0.11), bot + BOX_H / 2), "planks")
for sx in (-1, 1):
    for sy in (-1, 1):
        c.box((0.28, 0.28, BOX_H + 0.1), T(sx * BOX / 2, sy * BOX / 2, bot + BOX_H / 2), "beam")
    for z in (bot + 0.4, bot + BOX_H - 0.3):
        c.box((BOX + 0.1, 0.1, 0.16), T(0, sx * (BOX / 2 + 0.02), z), "iron")
        c.box((0.1, BOX + 0.1, 0.16), T(sx * (BOX / 2 + 0.02), 0, z), "iron")
cw = obj(c, "Counterweight", (0, -L2, H))

bl = Builder()
inner = BOX - 0.5
bl.box((inner, inner, 1.0), T(0, 0, 0.5), "stone")
for k in range(9):
    i, j = k % 3 - 1, k // 3 - 1
    bl.cyl(0.42, 0.5, T(i * 0.75, j * 0.75, 1.0 + 0.05 * ((k * 7) % 3)) @ RX(0.2 * i), "stone", segs=7)
ballast = obj(bl, "Ballast", (0, 0, bot + 0.25), cw)

# ---------------------------------------------------------------- winch and treadwheels
w = Builder()
w.cyl(0.28, 2 * (SX + 2.65) + 0.8, RY(math.pi / 2), "logs", segs=10)       # axle
w.cyl(0.6, 1.8, RY(math.pi / 2), "logs", segs=14)                          # rope drum
for sx in (-1, 1):
    w.cyl(0.78, 0.12, T(sx * 0.95, 0, 0) @ RY(math.pi / 2), "beam", segs=14)  # drum cheeks
    X = sx * WHEEL_X
    for side in (-1, 1):
        ring(w, WHEEL_R, X + side * 0.62, 0.14, 20, "beam")
        for k in range(8):
            ang = 2 * math.pi * k / 8
            beam(w, (X + side * 0.62, 0, 0), (X + side * 0.62, WHEEL_R * math.cos(ang), WHEEL_R * math.sin(ang)), 0.14, 0.18)
    for k in range(28):                                                    # treads
        ang = 2 * math.pi * k / 28
        w.box((1.36, 0.42, 0.07), T(X, (WHEEL_R - 0.04) * math.cos(ang), (WHEEL_R - 0.04) * math.sin(ang)) @ RX(ang + math.pi / 2), "planks")
    w.cyl(0.42, 1.36, T(X, 0, 0) @ RY(math.pi / 2), "beam", segs=10)       # hub
# Ratchet wheel and pawl stop on the left inner post.
w.cyl(0.7, 0.14, T(-SX + 0.45, 0, 0) @ RY(math.pi / 2), "iron", segs=16)
winch = obj(w, "Winch", (0, WINCH_Y, WINCH_Z))

# ---------------------------------------------------------------- trigger and pouch
t = Builder()
t.box((0.16, 0.22, 1.1), T(0, 0, -0.45), "iron")
t.box((0.16, 0.5, 0.14), T(0, 0.22, 0.05), "iron")
t.cyl(0.07, 0.35, RY(math.pi / 2), "iron", segs=6)
obj(t, "Trigger", tuple(TRIGGER))

pu = Builder()
pts = [(-0.45, 0.12), (-0.3, -0.05), (0.0, -0.12), (0.3, -0.05), (0.45, 0.12), (0.35, 0.14), (0.0, 0.0), (-0.35, 0.14)]
pu.prism(pts, 0.55, Matrix.Identity(4), "leather")
obj(pu, "Pouch", (0, 0, 0))

for ob in bpy.context.scene.objects:
    ob.select_set(True)
bpy.context.view_layer.objects.active = frame
bpy.ops.object.shade_flat()
path = ROOT / "assets/models/trebuchet.glb"
bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True)
print("EXPORTED", path, {o.name: len(o.data.polygons) for o in bpy.context.scene.objects})
