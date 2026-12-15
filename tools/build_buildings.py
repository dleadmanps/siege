# Nordic village buildings: thick thatch, plank walls, log posts, stone plinths.
# Exports assets/models/buildings/*.glb (origin = footprint centre at ground, front/door toward -Y in
# Blender, which is +Z in Godot), and a fractured copy of each building in
# assets/models/buildings/fractured/ for the destruction in the siege game.
# Run: blender --background --factory-startup --python tools/build_buildings.py
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blend_kit import *  # noqa: E402,F403

# ---------------------------------------------------------------- the buildings

# Small house
fresh(); b = Builder(); house(b, 5.6, 7.5, porch_on=False); ob = b.to_object("HouseSmall"); export(ob, "house_small"); export_fractured(ob, "house_small")

# House with porch
fresh(); b = Builder(); house(b, 6.6, 9.0); ob = b.to_object("HousePorch"); export(ob, "house_porch"); export_fractured(ob, "house_porch")

# Inn: big hall with a cross wing on the front-left, like a lodge
fresh(); b = Builder()
top, ridge = house(b, 9.0, 14.0, wall_h=3.6, pitch=52, floor=0.9)
# Side wing off the long +X wall, gable facing +X, slightly lower.
wing = Builder(T(4.5 + 3.4, 2.0, 0) @ RZ(math.pi / 2))
wing.bm.free(); wing.bm = b.bm; wing.uv = b.uv; wing.keys = b.keys
plinth(wing, 6.0, 7.0, 0.9)
wtop = body(wing, 6.0, 7.0, 0.9, 3.0, door=False)
gable_roof(wing, 6.0, 7.0, wtop, 50, overhang=0.8)
chimney(b, -2.4, 4.0, top - 1, ridge + 1.0)
ob = b.to_object("Inn"); export(ob, "inn"); export_fractured(ob, "inn")

# Barn / longhouse: wide doors, no windows, low walls under a big roof
fresh(); b = Builder()
plinth(b, 7.5, 15.0, 0.4, depth=1.0)
top = body(b, 7.5, 15.0, 0.4, 2.8, windows=False, door_w=2.6, plank_key="trim")
gable_roof(b, 7.5, 15.0, top, 50, overhang=1.0)
ob = b.to_object("Barn"); export(ob, "barn"); export_fractured(ob, "barn")

# Raised storehouse on log stilts
fresh(); b = Builder()
for sx in (1, -1):
    for sy in (1, -1):
        b.cyl(0.22, 1.6, T(sx * 1.6, sy * 2.1, 0.2), "logs")
        b.box((0.5, 0.5, 0.15), T(sx * 1.6, sy * 2.1, 1.05), "stone")
top = body(b, 4.0, 5.0, 1.2, 2.4, windows=False, door_w=0.9, plank_key="trim")
gable_roof(b, 4.0, 5.0, top, 50, overhang=0.7)
for s in range(4):
    b.box((1.0, 0.35, 0.3), T(0, -2.5 - 0.3 - s * 0.35, 1.2 - (s + 1) * 0.3 + 0.15), "trim")
ob = b.to_object("Storehouse"); export(ob, "storehouse"); export_fractured(ob, "storehouse")

# Mill: tall stone base so it can stand at the water's edge; the wheel goes on its -X wall.
# The wall's outer face is at x = -MILL_W/2; the bearing block marks the axle.
MILL_W, MILL_L, MILL_FLOOR = 7.0, 10.0, 1.4
fresh(); b = Builder()
b.box((MILL_W + 0.6, MILL_L + 0.6, MILL_FLOOR + 3.2), T(0, 0, (MILL_FLOOR - 3.2) / 2), "stone")
top = body(b, MILL_W, MILL_L, MILL_FLOOR, 3.4)
ridge = gable_roof(b, MILL_W, MILL_L, top, 50)
porch(b, MILL_W, MILL_L, MILL_FLOOR, top, depth=2.0)
b.box((0.6, 1.0, 1.0), T(-MILL_W / 2 - 0.35, 0, 0.0), "logs")       # axle bearing block
b.box((0.3, 2.2, 0.3), T(-MILL_W / 2 - 0.2, 0, 0.6), "logs")
b.box((0.3, 2.2, 0.3), T(-MILL_W / 2 - 0.2, 0, -0.6), "logs")
chimney(b, MILL_W * 0.2, MILL_L * 0.25, top - 1, ridge + 0.8)
ob = b.to_object("Mill"); export(ob, "mill"); export_fractured(ob, "mill")

# Plank bridge: span along X, deck at z = 0, gentle arch, log rails and piers.
fresh(); b = Builder()
SPAN, WIDTH = 24.0, 3.6
n = 40
for k in range(n):
    x = -SPAN / 2 + SPAN * (k + 0.5) / n
    z = 0.9 * (1 - (2 * x / SPAN) ** 2)
    slope = -0.9 * 2 * (2 * x / SPAN) * (2 / SPAN)
    b.box((SPAN / n + 0.02, WIDTH, 0.16), T(x, 0, z) @ RY(-math.atan(slope)), "trim")
for side in (1, -1):
    for k in range(n // 4 + 1):
        x = -SPAN / 2 + SPAN * k / (n // 4)
        z = 0.9 * (1 - (2 * x / SPAN) ** 2)
        b.cyl(0.12, 1.1, T(x, side * (WIDTH / 2 - 0.1), z + 0.55), "logs", segs=8)
    for k in range(n // 4):
        x0 = -SPAN / 2 + SPAN * k / (n // 4)
        x1 = x0 + SPAN / (n // 4)
        z0 = 0.9 * (1 - (2 * x0 / SPAN) ** 2) + 1.05
        z1 = 0.9 * (1 - (2 * x1 / SPAN) ** 2) + 1.05
        L = math.hypot(x1 - x0, z1 - z0)
        b.cyl(0.09, L, T((x0 + x1) / 2, side * (WIDTH / 2 - 0.1), (z0 + z1) / 2) @ RY(math.pi / 2 - math.atan2(z1 - z0, x1 - x0)), "logs", segs=8)
for x in (-SPAN / 4, 0.0, SPAN / 4):
    for side in (1, -1):
        b.cyl(0.2, 4.0, T(x, side * (WIDTH / 2 - 0.3), 0.9 * (1 - (2 * x / SPAN) ** 2) - 2.0), "logs", segs=8)
    b.box((0.3, WIDTH, 0.3), T(x, 0, 0.9 * (1 - (2 * x / SPAN) ** 2) - 0.25), "logs")
export(b.to_object("Bridge"), "bridge")

# Wattle fence section, 3 m long along X, centred.
fresh(); b = Builder()
random.seed(3)
for k in range(5):
    x = -1.5 + k * 0.75
    b.cyl(0.05, 1.15, T(x, 0, 0.5), "logs", segs=6)
for row in range(9):
    z = 0.12 + row * 0.1
    for k in range(8):
        x0 = -1.5 + k * 0.375
        yoff = 0.04 * (1 if (k + row) % 2 else -1)
        b.cyl(0.022, 0.4, T(x0 + 0.19, yoff, z) @ RY(math.pi / 2), "trim", segs=5)
export(b.to_object("Fence"), "fence")
