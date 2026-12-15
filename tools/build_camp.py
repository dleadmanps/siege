# Siege camp props and soldiers, after references/medieval-siege-camp (white conical tents with a
# dark scalloped band; soldiers in mail hauberks, nasal helmets and kite shields).
# Exports assets/models/camp/{tent, crates, ballast_stack, banner, banner_tall}.glb (soldier.glb:
# tools/build_crusader.py).
# Banners, pennants and tent canvas are real cloth grids, animated by world/cloth.gd.
# The soldier's limbs are separate objects (origins at the hips and shoulders) so the game can
# swing them as it walks.
# Run: blender --background --factory-startup --python tools/build_camp.py
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blend_kit import *  # noqa: E402,F403

CAMP = ROOT / "assets/models/camp"
CAMP.mkdir(parents=True, exist_ok=True)


def export_all(name):
    for ob in bpy.context.scene.objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = next(iter(bpy.context.scene.objects))
    bpy.ops.object.shade_flat()
    for ob in bpy.context.scene.objects:          # cloth and round parts: smooth by angle
        if ob.get("smooth"):
            bpy.ops.object.select_all(action="DESELECT")
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(50))
    for ob in bpy.context.scene.objects:
        ob.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(CAMP / f"{name}.glb"), export_format="GLB", use_selection=True,
                              export_apply=True)
    print("EXPORTED", name)


# ---------------------------------------------------------------- cloth (banners, tents)
# Cloth parts are real subdivided grids with their own UVs (u across, v down from the pinned edge,
# 0..1), named so world/cloth.gd can find them:
#   *Cloth*         simulated / waving fabric (a regular grid; UV (0,0) is the pinned corner)
#   *PinLeft*       pinned along the u = 0 column (flags on a pole) instead of the top row
#   TentCanvas*     tent canvas, billowed by world/canvas.gdshader
# The glb materials below are a stand-in (dyed fabric textures); cloth.gd swaps in the shaders.
FAB = ROOT / "assets/textures/fabric"


def fabric_mat(name, asset, tint, dye=True):
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 0.95
    alb = nt.nodes.new("ShaderNodeTexImage")
    alb.image = tinted_image(FAB / f"{asset}_{'dye' if dye else 'albedo'}.png", tint)
    nt.links.new(alb.outputs["Color"], bsdf.inputs["Base Color"])
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(str(FAB / f"{asset}_normal.png"))
    n.image.colorspace_settings.name = "Non-Color"
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(n.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def cloth_grid(name, w, h, nu, nv, matrix, material, tiles=1.0):
    """A w x h grid hanging down -Z from its top-left corner (the origin), nu x nv quads."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vs = [[bm.verts.new(matrix @ Vector((w * i / nu, 0.0, -h * j / nv))) for i in range(nu + 1)]
          for j in range(nv + 1)]
    for j in range(nv):
        for i in range(nu):
            f = bm.faces.new((vs[j][i], vs[j + 1][i], vs[j + 1][i + 1], vs[j][i + 1]))
            f.smooth = True
            for loop, (a, b) in zip(f.loops, ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))):
                # glTF flips V: Blender v = 1 - j/nv arrives in Godot as UV.y = j/nv.
                loop[uv].uv = (a / nu, 1.0 - b / nv)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    ob["smooth"] = True
    return ob


def smooth_parts(name, build):
    """A Builder object of round parts (poles, ropes), shaded smooth by angle."""
    b = Builder()
    build(b)
    ob = b.to_object(name)
    ob["smooth"] = True
    return ob


# Bell tent: smooth canvas cone on a short wall, the canvas sagging between the eight guy ropes
# and the wall stakes, a dark scalloped valance, a door with a half-tied flap and a pennant.
fresh()
R, WALL, TOP = 2.6, 1.3, 4.2
SEG, ROOF_RINGS, WALL_RINGS = 72, 16, 6
canvas = fabric_mat("tent_canvas", "hessian_380", (1.0, 0.95, 0.85), dye=True)
dark = fabric_mat("tent_valance", "hessian_380", (0.16, 0.13, 0.11), dye=True)


def tent_point(a, t, wall):
    """Canvas point at angle a; t runs 0..1 up the wall (wall=True) or from eave to apex."""
    s = 0.5 - 0.5 * math.cos(8 * a)          # 0 at the guy ropes, 1 midway between them
    if wall:
        r = R - 0.045 * s * math.sin(math.pi * t) + 0.04 * (1 - t) ** 3
        z = WALL * t - (0.05 * s if t == 1.0 else 0.0)
    else:
        sag = math.sin(math.pi * t)
        r = (R + 0.05) * (1 - t) + 0.07 * t - 0.11 * s * sag ** 0.8
        z = WALL + (TOP - WALL) * t - 0.13 * sag - 0.05 * s * (1 - t) ** 2
    return Vector((r * math.cos(a), r * math.sin(a), z))


bm = bmesh.new()
uvl = bm.loops.layers.uv.new("UVMap")
rows = [(k / WALL_RINGS, True) for k in range(WALL_RINGS + 1)] + [(k / ROOF_RINGS, False) for k in range(ROOF_RINGS + 1)]
grid = [[bm.verts.new(tent_point(2 * math.pi * i / SEG, t, w)) for i in range(SEG)] for t, w in rows]
vlen = [0.0]
for r in range(1, len(rows)):
    vlen.append(vlen[-1] + (grid[r][0].co - grid[r - 1][0].co).length)
for r in range(len(rows) - 1):
    if (grid[r][0].co - grid[r + 1][0].co).length < 1e-4:
        continue                                  # wall top and eave start share a ring
    for i in range(SEG):
        j = (i + 1) % SEG
        f = bm.faces.new((grid[r][i], grid[r][j], grid[r + 1][j], grid[r + 1][i]))
        f.smooth = True
        for loop, (rr, ii) in zip(f.loops, ((r, i), (r, i + 1), (r + 1, i + 1), (r + 1, i))):
            radius = max(0.3, grid[rr][0].co.xy.length)
            loop[uvl].uv = (ii / SEG * 2 * math.pi * radius / 2.0, vlen[rr] / 2.0)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
me = bpy.data.meshes.new("TentCanvas")
bm.to_mesh(me)
bm.free()
me.materials.append(canvas)
ob = bpy.data.objects.new("TentCanvas", me)
bpy.context.collection.objects.link(ob)
ob["smooth"] = True

# Valance: a dark band hanging from the eave; the scallops are cut by alpha in canvas.gdshader.
bm = bmesh.new()
uvl = bm.loops.layers.uv.new("UVMap")
ring = []
for i in range(SEG):
    a = 2 * math.pi * i / SEG
    p = tent_point(a, 0.0, False)
    out = Vector((math.cos(a), math.sin(a), 0)) * 0.04
    ring.append((bm.verts.new(p + out), bm.verts.new(p + out + Vector((0, 0, -0.42)))))
for i in range(SEG):
    j = (i + 1) % SEG
    f = bm.faces.new((ring[i][0], ring[j][0], ring[j][1], ring[i][1]))
    f.smooth = True
    for loop, (ii, v) in zip(f.loops, ((i, 0), (i + 1, 0), (i + 1, 1), (i, 1))):
        loop[uvl].uv = (ii / SEG * 2 * math.pi * R / 2.0, 1.0 - v)
me = bpy.data.meshes.new("TentCanvasValance")
bm.to_mesh(me)
bm.free()
me.materials.append(dark)
ob = bpy.data.objects.new("TentCanvasValance", me)
bpy.context.collection.objects.link(ob)
ob["smooth"] = True

# Door at -Y: a dark opening on the wall and a flap hanging over most of it.
door = Builder()
door.box((1.0, 0.02, 1.2), T(0, -R - 0.005, 0.6), "canvas_dark")
door.to_object("TentDoor")
cloth_grid("TentFlapCloth", 0.78, 1.28, 8, 12, T(-0.22, -R - 0.05, 1.3), canvas)


def tent_wood(b):
    b.cyl(0.05, 1.5, T(0, 0, TOP + 0.45), "logs", segs=12, radius2=0.04)   # pole above the apex
    b.cyl(0.11, 0.12, T(0, 0, TOP + 0.02), "leather", segs=16, radius2=0.06)  # apex cap
    b.cyl(0.055, 0.1, T(0, 0, TOP + 1.22), "iron", segs=12, radius2=0.0)
    for k in range(8):                                     # guy ropes and pegs
        a = 2 * math.pi * k / 8
        p0 = tent_point(a, 0.0, False) + Vector((math.cos(a), math.sin(a), 0)) * 0.03
        p1 = Vector(((R + 1.6) * math.cos(a), (R + 1.6) * math.sin(a), 0.05))
        d = p1 - p0
        rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
        b.cyl(0.012, d.length, Matrix.Translation((p0 + p1) / 2) @ rot, "cloth_cream", segs=6)
        b.cyl(0.035, 0.35, T(p1.x, p1.y, 0.1) @ RY(0.25), "logs", segs=8)


smooth_parts("TentWood", tent_wood)
# Pennant at the pole top, pinned along the pole; its tapering shape is cut by alpha.
pen = fabric_mat("pennant", "rough_linen", (0.5, 0.06, 0.05))
cloth_grid("TentPennantClothPinLeft", 0.95, 0.36, 12, 6, T(0.045, 0, TOP + 1.12), pen)
export_all("tent")

# Crates and barrels.
fresh(); b = Builder()
random.seed(5)
for k, (x, y, s) in enumerate(((0, 0, 0.9), (1.0, 0.2, 0.8), (0.4, 0.1, 0.75))):
    z = s / 2 + (0.9 if k == 2 else 0.0)
    b.box((s, s, s), T(x, y, z) @ RZ(random.uniform(-0.3, 0.3)), "planks")
for x, y in ((-1.1, 0.3), (-1.0, -0.7)):
    b.cyl(0.4, 1.0, T(x, y, 0.5), "trim", segs=12)
    for z in (0.15, 0.85):
        b.cyl(0.42, 0.06, T(x, y, z), "iron", segs=12)
b.to_object("Crates")
export_all("crates")

# Stack of one-tonne ballast blocks beside the trebuchet.
fresh(); b = Builder()
random.seed(9)
for i in range(4):
    for j in range(3):
        for k in range(2 if (i + j) % 3 else 3):
            b.box((0.78, 0.78, 0.6), T(i * 0.85 - 1.3, j * 0.85 - 0.85, 0.3 + k * 0.62) @ RZ(random.uniform(-0.08, 0.08)), "stone")
b.to_object("BallastStack")
export_all("ballast_stack")

# War banner on a tall pole: a long banner hung from a crossbar through a top sleeve
# (swallowtail and fraying cut by alpha in cloth.gdshader).
fresh()
POLE, BAR_Z = 7.4, 6.95
red = fabric_mat("banner_red", "rough_linen", (0.48, 0.05, 0.04))


def banner_wood(b):
    b.cyl(0.065, POLE, T(0, 0, POLE / 2), "logs", segs=16, radius2=0.048)
    b.cyl(0.05, 0.32, T(0, 0, POLE + 0.14), "iron", segs=12, radius2=0.0)      # spear finial
    b.cyl(0.07, 0.06, T(0, 0, POLE - 0.02), "iron", segs=12)
    b.cyl(0.032, 1.62, T(0.78, 0, BAR_Z) @ RY(math.pi / 2), "logs", segs=10)   # crossbar
    b.cyl(0.06, 0.12, T(0, 0, BAR_Z), "iron", segs=12)                         # lashing collar
    for x in (0.08, 1.52):                                                      # bar end caps
        b.cyl(0.04, 0.05, T(x, 0, BAR_Z) @ RY(math.pi / 2), "iron", segs=10)


smooth_parts("BannerPole", banner_wood)
sl = Builder()
sl.cyl(0.05, 1.28, T(0.78, 0, BAR_Z) @ RY(math.pi / 2), "cloth_red", segs=14)
sleeve = sl.to_object("BannerSleeve")
sleeve.data.materials[0] = red
sleeve["smooth"] = True
cloth_grid("BannerCloth", 1.2, 3.7, 16, 32, T(0.18, 0, BAR_Z - 0.04), red)
export_all("banner")

# Tall standard: a long pennon streaming from a 9 m pole, lashed along the pole.
fresh()
POLE = 9.2
red = fabric_mat("banner_red", "rough_linen", (0.48, 0.05, 0.04))


def standard_wood(b):
    b.cyl(0.07, POLE, T(0, 0, POLE / 2), "logs", segs=16, radius2=0.045)
    b.cyl(0.045, 0.45, T(0, 0, POLE + 0.2), "iron", segs=12, radius2=0.0)
    b.cyl(0.06, 0.07, T(0, 0, POLE - 0.03), "iron", segs=12)
    for z in (POLE - 0.22, POLE - 1.45):                                       # lashings
        b.cyl(0.058, 0.05, T(0, 0, z), "leather", segs=12)


smooth_parts("StandardPole", standard_wood)
cloth_grid("StandardClothPinLeft", 3.2, 1.25, 32, 12, T(0.05, 0, POLE - 0.2), red)
export_all("banner_tall")

# Soldiers: the rigged crusader is built by tools/build_crusader.py (same soldier.glb).
