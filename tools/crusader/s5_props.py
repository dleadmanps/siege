"""Stage 5: what he carries, sculpted: spear, sword in its scabbard, and the heater shield slung on
his back by its guige, with the Orthodox cross on its face.

    blender -b --factory-startup --python tools/crusader/s5_props.py
Reads assets_src/crusader/surcoat.blend (for fitting the strap); writes
assets_src/crusader/props.blend (Spear.Shaft, Spear.Head, Sword.Hilt, Sword.Scabbard, Sword.Chape,
Shield, Shield.Cross, Shield.Guige).
"""
import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sculpt import Sculpt, apply_all, remesh, skin_base  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets_src/crusader/props.blend"
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "assets_src/crusader/surcoat.blend"))
scene = bpy.context.scene
keep_ref = {o.name for o in scene.objects}
# laid out in the old frame on his own clothes (see warp.py), then carried back onto him
import warp  # noqa: E402
from joints import J  # noqa: E402
refs = [o for o in scene.objects if o.type == "MESH"]
real = {o.name: o.data.copy() for o in refs}
warp.to_old(refs)

# a collision proxy of everything he wears, to lay the guige over
bm_ref = bmesh.new()
for o in scene.objects:
    if o.type == "MESH":
        b2 = bmesh.new()
        b2.from_mesh(o.data)
        b2.transform(o.matrix_world)
        tmp = bpy.data.meshes.new("t")
        b2.to_mesh(tmp)
        bm_ref.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
        b2.free()
bvh_ref = BVHTree.FromBMesh(bm_ref)
rng = random.Random(5)
made = []

# ---------------------------------------------------------------- spear
G = Vector((-0.264, -0.038, 0.0))          # the shaft runs through the right fist's channel
z0, z1 = 0.07, 2.28
pts = [((G.x, G.y, z0 + (z1 - z0) * t), (0.0155 - 0.0022 * t, 0.0155 - 0.0022 * t)) for t in np.linspace(0, 1, 12)]
shaft = skin_base("Spear.Shaft", pts, [(i, i + 1) for i in range(11)], voxel=0.0016, smooth_iters=2)
ss = Sculpt(shaft)
for k in range(26):                                         # grain: long shallow grooves
    a = rng.uniform(0, 2 * math.pi)
    za = rng.uniform(z0, z1 - 0.3)
    zb = za + rng.uniform(0.15, 0.6)
    r = 0.0145
    p0 = (G.x + r * math.cos(a), G.y + r * math.sin(a), za)
    p1 = (G.x + r * math.cos(a + 0.05), G.y + r * math.sin(a + 0.05), zb)
    ss.crease([p0, p1], 0.0025, 0.0005, pinch=0.2)
ss.dents(40, (0.003, 0.01), (0.0002, 0.0008), seed=2)
made.append(shaft)

head_nodes = [((G.x, G.y, z1 - 0.02), (0.019, 0.019)), ((G.x, G.y, z1 + 0.07), (0.016, 0.016)),
              ((G.x, G.y, z1 + 0.1), (0.011, 0.011)), ((G.x, G.y, z1 + 0.15), (0.032, 0.0065)),
              ((G.x, G.y, z1 + 0.22), (0.031, 0.0055)), ((G.x, G.y, z1 + 0.29), (0.017, 0.004)),
              ((G.x, G.y, z1 + 0.34), (0.002, 0.0015))]
head = skin_base("Spear.Head", head_nodes, [(i, i + 1) for i in range(6)], voxel=0.0011, smooth_iters=2)
hs = Sculpt(head)
# flatten the blade faces to a lozenge section and draw up the midrib
for sgn in (1, -1):
    n = Vector((0, sgn, 0))
    hs.flatten((G.x, G.y + sgn * 0.004, z1 + 0.22), 0.13, tuple(n), s=0.8, mode="scrape",
               where=lambda c: (c[:, 2] > z1 + 0.11).astype(float))
hs.ridge([(G.x, G.y, z1 + 0.11), (G.x, G.y, z1 + 0.32)], 0.006, 0.0012, pinch=0.4)
for sx in (1, -1):                                          # the edges ground keen
    hs.ridge([(G.x + sx * 0.03, G.y, z1 + 0.15), (G.x + sx * 0.026, G.y, z1 + 0.24), (G.x, G.y, z1 + 0.34)],
             0.004, 0.0, pinch=0.6)
for zr in (z1 - 0.01, z1 + 0.06):                           # socket rings and its rivet
    hs.ridge([(G.x + 0.02 * math.cos(a), G.y + 0.02 * math.sin(a), zr) for a in np.linspace(0, 2 * math.pi, 25)],
             0.003, 0.0012, pinch=0.3)
hs.draw([(G.x, G.y - 0.0175, z1 + 0.02)], 0.004, 0.002)
hs.dents(10, (0.003, 0.008), (0.0002, 0.0005), seed=4)
made.append(head)

# ---------------------------------------------------------------- sword in its scabbard, on the left hip
MOUTH = Vector((0.205, -0.03, 1.035))
TIP = Vector((0.225, 0.2, 0.34))
d = (TIP - MOUTH).normalized()
side = Vector((1, 0, 0))
flat = d.cross(side).normalized()           # the blade's flat faces outward-ish


def along(t, off=0.0):
    return MOUTH + (TIP - MOUTH) * t + flat * off


sc_nodes = [(tuple(along(t)), (0.026 - 0.012 * t, 0.011 - 0.004 * t)) for t in np.linspace(0, 1, 10)]
scab = skin_base("Sword.Scabbard", sc_nodes, [(i, i + 1) for i in range(9)], voxel=0.0015, smooth_iters=2)
sb = Sculpt(scab)
sb.ridge([tuple(along(0.02)), tuple(along(0.98))], 0.004, 0.0012, pinch=0.3)        # the seam down the face
for t in (0.05, 0.18):                                                                # leather bands
    ring = [tuple(along(t) + side * 0.027 * math.cos(a) + flat * 0.012 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 25)]
    sb.draw(ring, 0.008, 0.0016)
sb.dents(25, (0.004, 0.012), (0.0003, 0.0008), seed=6)
made.append(scab)

chape = skin_base("Sword.Chape", [(tuple(along(0.86)), (0.016, 0.0085)), (tuple(along(0.97)), (0.012, 0.007)),
                                  (tuple(along(1.005)), (0.005, 0.004))], [(0, 1), (1, 2)], voxel=0.0012, smooth_iters=2)
Sculpt(chape).ridge([tuple(along(0.87)), tuple(along(1.0))], 0.004, 0.001, pinch=0.4)
made.append(chape)

up = -d
GUARD = MOUTH + up * 0.012
cross_nodes = [(tuple(GUARD + side * x + up * (0.006 * (abs(x) / 0.095) ** 2)), (0.0065, 0.0065)) for x in np.linspace(-0.095, 0.095, 9)]
grip_nodes = [(tuple(GUARD + up * (0.01 + 0.095 * t)), (0.0135, 0.0115)) for t in np.linspace(0, 1, 5)]
pommel_c = GUARD + up * 0.13
pom_nodes = [(tuple(pommel_c - flat * 0.011), (0.028, 0.028)), (tuple(pommel_c + flat * 0.011), (0.028, 0.028))]
nodes = cross_nodes + grip_nodes + pom_nodes
edges = [(i, i + 1) for i in range(8)] + [(9 + i, 10 + i) for i in range(4)] + [(14, 15)]
hilt = skin_base("Sword.Hilt", nodes, edges, voxel=0.0011, smooth_iters=2)
hl = Sculpt(hilt)
# the grip's wire wrap: a tight helix of creases; the wheel pommel's dished face and rim
helix = [tuple(GUARD + up * (0.012 + 0.09 * t) + side * 0.0135 * math.cos(t * 40) + flat * 0.0118 * math.sin(t * 40))
         for t in np.linspace(0, 1, 160)]
hl.crease(helix, 0.0018, 0.0006, pinch=0.2)
for sgn in (1, -1):
    hl.flatten(tuple(pommel_c + flat * sgn * 0.017), 0.03, tuple(flat * sgn), s=0.9, mode="scrape")
    hl.draw([tuple(pommel_c + flat * sgn * 0.016)], 0.014, -0.0025)
hl.dents(8, (0.002, 0.006), (0.0002, 0.0005), seed=7)
made.append(hilt)

# ---------------------------------------------------------------- heater shield on his back
SW, SH, CR = 0.54, 0.68, 0.75                 # width, height, curve radius
step = 0.008
cols, rows = int(SW / step), int(SH / step)


def in_heater(x, y):
    # flat top, straight sides for a third of the height, then arcs meeting in a point
    if y > 0 or y < -SH:
        return False
    if y > -SH * 0.33:
        return abs(x) <= SW / 2
    # each side an arc of a circle through the side and the point
    R = SW
    cx = -SW / 2 + R if x < 0 else SW / 2 - R
    cy = -SH * 0.33
    return (x - cx) ** 2 + (y - cy) ** 2 <= R * R and y >= -SH


verts, faces, vi = [], [], {}
for i in range(cols + 1):
    for j in range(rows + 1):
        x, y = -SW / 2 + i * step, -j * step
        vi[(i, j)] = len(verts)
        verts.append((x, CR - math.sqrt(max(CR * CR - x * x, 0.0)), y))
for i in range(cols):
    for j in range(rows):
        cx, cy = -SW / 2 + (i + 0.5) * step, -(j + 0.5) * step
        if in_heater(cx, cy):
            faces.append((vi[(i, j)], vi[(i, j + 1)], vi[(i + 1, j + 1)], vi[(i + 1, j)]))
me = bpy.data.meshes.new("Shield")
me.from_pydata(verts, [], faces)
shield = bpy.data.objects.new("Shield", me)
scene.collection.objects.link(shield)
bm = bmesh.new()
bm.from_mesh(me)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
bm.to_mesh(me)
sol = shield.modifiers.new("t", "SOLIDIFY")
sol.thickness = 0.02
sol.offset = 1.0
apply_all(shield)
remesh(shield, 0.0022)
shs = Sculpt(shield)
shs.smooth(iters=2, s=0.4)
# the leather-bound rim: a raised roll round the edge of the face
bmr = bmesh.new()
bmr.from_mesh(shield.data)
outline = []
for t in np.linspace(0, 1, 240):
    # walk the outline: top edge, right side, right arc to the point, left arc, left side
    pass
bmr.free()
face_pts = shs.co[:, 1] < 0.02                                    # the painted (front, -Y local) side
xy = shs.co[:, [0, 2]]


def edge_dist(c):
    # distance in from the heater's outline, approximated on a fine grid of outline points
    return np.min(np.linalg.norm(c[:, None, [0, 2]] - OUTLINE[None, :, :], axis=2), axis=1)


op = []
for x in np.linspace(-SW / 2, SW / 2, 60):
    op.append((x, 0.0))
for y in np.linspace(0, -SH * 0.33, 25):
    op += [(-SW / 2, y), (SW / 2, y)]
for a in np.linspace(0, 1, 80):
    # arcs from the side bottoms to the point
    y = -SH * 0.33 - a * (SH * 0.67)
    for sgn in (1, -1):
        R = SW
        cx = sgn * (SW / 2 - R)
        x = cx + sgn * math.sqrt(max(R * R - (y + SH * 0.33) ** 2, 0.0))
        op.append((x, y))
OUTLINE = np.array(op)
ed = np.zeros(len(shs.co))
for k in range(0, len(shs.co), 20000):
    ed[k:k + 20000] = edge_dist(shs.co[k:k + 20000])
roll = np.clip(1.0 - ed / 0.02, 0, 1) ** 1.5
shs.co += shs.nrm * (roll * 0.004)[:, None]
shs.commit()
# battle damage on the face: sword cuts and arrow-strikes, and general knocks
for k in range(9):
    x0, y0 = rng.uniform(-0.2, 0.2), rng.uniform(-0.55, -0.05)
    a = rng.uniform(0, math.pi)
    L = rng.uniform(0.04, 0.12)
    p0 = (x0, 0.0, y0)
    p1 = (x0 + L * math.cos(a), 0.0, y0 + L * math.sin(a))
    shs.crease([p0, p1], 0.004, 0.0025, pinch=0.6, facing=(0, -1, 0))
shs.dents(50, (0.006, 0.03), (0.0004, 0.0018), seed=12)
# materials by surface: painted face, wooden back, leather rim
shield.data.materials.append(bpy.data.materials.new("linen"))
shield.data.materials.append(bpy.data.materials.new("wood"))
shield.data.materials.append(bpy.data.materials.new("leather"))
cen = np.array([p.center for p in shield.data.polygons])
nz = np.array([p.normal for p in shield.data.polygons])
ed_f = np.zeros(len(cen))
for k in range(0, len(cen), 20000):
    ed_f[k:k + 20000] = edge_dist(cen[k:k + 20000])
mat = np.where(ed_f < 0.012, 2, np.where(nz[:, 1] < 0, 0, 1))
shield.data.polygons.foreach_set("material_index", mat.astype(np.int32))
made.append(shield)

# the cross on the face (same pattern as the chest), projected onto the curve
H = 0.46
TOP = -0.06
T = 0.12 * H


def inside_cross(x, z):
    dd = TOP - z
    if abs(x) <= T / 2 and 0 <= dd <= H:
        return True
    if abs(dd - 0.13 * H) <= T * 0.45 and abs(x) <= 0.22 * H:
        return True
    if abs(dd - 0.32 * H) <= T / 2 and abs(x) <= 0.42 * H:
        return True
    if abs(x) <= 0.25 * H:
        dc = 0.76 * H + (x / (0.25 * H)) * 0.1 * H
        if abs(dd - dc) <= T * 0.45:
            return True
    return False


cv, cf, idx = [], [], {}
xs = np.arange(-0.13, 0.13 + 1e-9, 0.003)
zs = np.arange(TOP - H - 0.01, TOP + 0.01, 0.003)
for i, x in enumerate(xs):
    for j, z in enumerate(zs):
        idx[(i, j)] = len(cv)
        cv.append((x, -0.3, z))
for i in range(len(xs) - 1):
    for j in range(len(zs) - 1):
        if inside_cross((xs[i] + xs[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2):
            cf.append((idx[(i, j)], idx[(i + 1, j)], idx[(i + 1, j + 1)], idx[(i, j + 1)]))
cme = bpy.data.meshes.new("Shield.Cross")
cme.from_pydata(cv, [], cf)
cross = bpy.data.objects.new("Shield.Cross", cme)
scene.collection.objects.link(cross)
cb = bmesh.new()
cb.from_mesh(cme)
bmesh.ops.delete(cb, geom=[v for v in cb.verts if not v.link_faces], context="VERTS")
cb.to_mesh(cme)
sw = cross.modifiers.new("w", "SHRINKWRAP")
sw.target = shield
sw.wrap_method = "PROJECT"
sw.use_project_y = True
sw.use_negative_direction = True
sw.use_positive_direction = True
sw.wrap_mode = "OUTSIDE_SURFACE"
sw.offset = 0.0006
apply_all(cross)
made.append(cross)

# hang it on his back: painted face out (+Y in the world), point down, tipped a little
M = Matrix.Translation((0.0, 0.198, 1.43)) @ Matrix.Rotation(math.radians(180), 4, "Z") @ Matrix.Rotation(math.radians(-6), 4, "X") @ Matrix.Rotation(math.radians(8), 4, "Y")
for o in (shield, cross):
    o.data.transform(M)

# the guige: from the shield's top corner over his right shoulder, under the arm and back
path = [(-0.2, 0.21, 1.43), (-0.17, 0.08, 1.505), (-0.15, -0.07, 1.47), (-0.14, -0.13, 1.36),
        (-0.17, -0.1, 1.24), (-0.19, 0.04, 1.2), (-0.2, 0.18, 1.2)]
fitted = []
for p in path:
    loc, nrm, _, _ = bvh_ref.find_nearest(Vector(p))
    fitted.append(((loc + nrm * 0.012) if loc else Vector(p)))
nodes = [(tuple(p), (0.017, 0.0035)) for p in fitted]
guige = skin_base("Shield.Guige", nodes, [(i, i + 1) for i in range(len(nodes) - 1)], voxel=0.0016, smooth_iters=2)
Sculpt(guige).dents(12, (0.004, 0.01), (0.0002, 0.0006), seed=13)
made.append(guige)

# ---------------------------------------------------------------- onto the man
for o in refs:
    o.data = real[o.name]
by = {o.name: o for o in made}


def shift(names, d):
    for n in names:
        if n in by:
            by[n].data.transform(Matrix.Translation(d))


# the spear goes through his right fist: the hollow inside his curled fingers (joints.json)
fist = J["grip.R"]
spear = [n for n in by if n.startswith("Spear")]
shift(spear, Vector((fist.x - G.x, fist.y - G.y, 0.0)))      # butt stays on the ground
# the sword hangs from his belt at the left hip, the shield on his back: each moves as one piece
shift([n for n in by if n.startswith("Sword")], warp.point_to_new(MOUTH) - MOUTH)
sh = [n for n in by if n.startswith("Shield") and n != "Shield.Guige"]
anchor = Vector((0.0, 0.198, 1.43))
shift(sh, warp.point_to_new(anchor) - anchor)
# then stand the shield a finger clear of his back
coat = bpy.data.objects["Surcoat"]
cb = BVHTree.FromObject(coat, bpy.context.evaluated_depsgraph_get())
gap = min((bvh_hit[3] for bvh_hit in (cb.find_nearest(by["Shield"].matrix_world @ v.co) for v in list(by["Shield"].data.vertices)[::25]) if bvh_hit[0] is not None), default=1.0)
shift(sh, Vector((0.0, max(0.0, 0.012 - gap) + 0.0, 0.0)))
# the strap follows his shoulder
warp.to_new([by["Shield.Guige"]])
print("FIT guige", warp.fit_out([by["Shield.Guige"]], coat, 0.006))

for o in list(scene.objects):
    if o.name in keep_ref:
        bpy.data.objects.remove(o)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
for o in made:
    print("PROP", o.name, len(o.data.vertices))
