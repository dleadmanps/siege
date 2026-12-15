"""Stage 2: the linen surcoat, draped, then sculpted.

A sleeveless surcoat cut long and full, split front and back from the hem for riding. It is
hung on the sculpted body (stage 1) and run through Blender's cloth solver: the belt is drawn in
round the waist while it falls, so the spare cloth gathers into real folds above and below the
belt and the skirt drapes over the legs. The draped cloth is then sculpted: folds deepened and
sharpened, drag lines from the shoulders, side seams and a turned hem, given thickness, and the
belt and the red Orthodox cross (sewn-on, so it follows every fold) are added on top.

    blender -b --factory-startup --python tools/crusader/s2_surcoat.py
Reads assets_src/crusader/body.blend, writes assets_src/crusader/surcoat.blend
(objects Mail, Surcoat, Belt, CrossPatch).
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sculpt import Sculpt, apply_all  # noqa: E402
from joints import J  # noqa: E402

# His landmarks: the cut was first laid out on the old sculpted body; Z() carries those heights
# onto this man (ankle, knee, hip joint, shoulder joint, eyes).
_ZL = [(0.0, 0.0), (0.5, J["knee.L"].z), (0.93, J["pelvis"].z), (1.44, J["shoulder.L"].z), (1.622, J["eye.L"].z),
       (2.2, J["eye.L"].z + 0.578)]


def Z(z):
    return float(np.interp(z, [a for a, _ in _ZL], [b for _, b in _ZL]))


SHX = J["shoulder.L"].x

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assets_src/crusader/body.blend"
OUT = ROOT / "assets_src/crusader/surcoat.blend"
bpy.ops.wm.open_mainfile(filepath=str(SRC))
scene = bpy.context.scene
body = bpy.data.objects["Mail"]

# ---------------------------------------------------------------- collider (a lighter copy)
# His torso and legs only: the surcoat hangs past his arms, it never wraps them. Built from the
# man himself (his skin weights say what is arm), grown out by the thickness of the mail.
man = bpy.data.objects["Man"]
col = man.copy()
col.data = man.data.copy()
col.name = "Collider"
scene.collection.objects.link(col)
arm_g = {g.index for g in col.vertex_groups if g.name.startswith("DEF-") and
         any(k in g.name for k in ("upper_arm", "forearm", "hand", "palm", "finger", "thumb"))}
bm = bmesh.new()
bm.from_mesh(col.data)
dl = bm.verts.layers.deform.active
bmesh.ops.delete(bm, geom=[v for v in bm.verts if sum(w for g, w in v[dl].items() if g in arm_g) > 0.5],
                 context="VERTS")
bm.to_mesh(col.data)
bm.free()
col.vertex_groups.clear()
col.data.materials.clear()
dec = col.modifiers.new("dec", "DECIMATE")
dec.ratio = 0.15
apply_all(col)
cm = col.modifiers.new("collision", "COLLISION")
col.collision.thickness_outer = 0.022
col.collision.cloth_friction = 8.0

bm_body = bmesh.new()
bm_body.from_mesh(body.data)
bvh = BVHTree.FromBMesh(bm_body)

def body_radius(a, z):
    d = Vector((math.sin(a), -math.cos(a), 0.0))
    hit = bvh.ray_cast(Vector((0.0, 0.01, z)), d, 0.5)
    return (hit[0] - Vector((0.0, 0.01, z))).length if hit[0] else 0.2


# ---------------------------------------------------------------- the cut cloth
# A grid wrapped round the man: each column runs from the neckline (low at the front and back,
# up on the shoulders) to the hem, sitting a finger clear of the mail above the hips and flaring
# into a long full skirt below. Round armholes and the riding slits are cut out of it.
SEG = 120
Z_HEM = Z(0.4)
BELT = Z(0.985)   # on his hips, just above the hip joints
Z_HIP, Z_SH, Z_MID = Z(0.92), Z(1.38), Z(1.15)
ROWS = 78


def top_z(sa):
    return Z(1.425) + 0.05 * min(1.0, abs(sa) / 0.7) ** 1.5


verts, grid = [], {}
for i in range(SEG):
    a = 2 * math.pi * i / SEG
    sa, ca = math.sin(a), -math.cos(a)
    zt = top_z(sa)
    r_hip = max(body_radius(a, Z_HIP - 0.025 * k) for k in range(6)) + 0.022   # clear of his seat
    for j in range(ROWS + 1):
        z = zt - (zt - Z_HEM) * j / ROWS
        if z > Z_HIP:
            r = body_radius(a, z) + (0.022 if z > Z_SH else 0.034 if z > Z_MID else 0.03)
            if z > Z_SH:
                r = min(max(r, 0.115), SHX + 0.005)       # straps lie on the shoulder, not past it
            full = 1.0
        else:
            t = (Z_HIP - z) / (Z_HIP - Z_HEM)
            r = r_hip + t * 0.075 + t * t * 0.02
            full = 1.08
        grid[(i, j)] = len(verts)
        verts.append((sa * r * full, ca * r * (1.0 + (full - 1.0) * 0.5) + 0.01, z))

faces = []
for i in range(SEG):
    a = 2 * math.pi * (i + 0.5) / SEG
    sa = math.sin(a)
    zt = top_z(sa)
    for j in range(ROWS):
        z = zt - (zt - Z_HEM) * (j + 0.5) / ROWS
        # round armholes, centred under each shoulder
        if ((abs(sa) - 1.0) / 0.34) ** 2 + ((z - Z(1.345)) / 0.14) ** 2 < 1.0:
            continue
        # the riding slits, front and back, from the hem to the fork
        if z < Z(0.79) and abs(sa) < 0.04:
            continue
        faces.append((grid[(i, j)], grid[((i + 1) % SEG, j)], grid[((i + 1) % SEG, j + 1)], grid[(i, j + 1)]))

me = bpy.data.meshes.new("Surcoat")
me.from_pydata(verts, [], faces)
me.validate()
cloth = bpy.data.objects.new("Surcoat", me)
scene.collection.objects.link(cloth)
bm = bmesh.new()
bm.from_mesh(me)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
bm.to_mesh(me)
bm.free()
print("CLOTH verts", len(me.vertices))
_bad = []
for v in me.vertices:
    loc, nrm, _, _ = bvh.find_nearest(v.co)
    if loc is not None and (v.co - loc).dot(nrm) < 0.012:
        _bad.append(tuple(round(c, 3) for c in v.co))
print("CLOTH near/inside body", len(_bad), _bad[:: max(1, len(_bad) // 25)])

# pins: the shoulder straps (where it lies on the mail) and the belt line
pin = cloth.vertex_groups.new(name="pin")
co = np.array([v.co for v in me.vertices])
for v in me.vertices:
    x, y, z = v.co
    w = 0.0
    if z > top_z(math.sin(math.atan2(x, -(y - 0.01)))) - 0.012:
        w = 1.0
    elif abs(z - BELT) < 0.012:
        w = 1.0
    if w:
        pin.add([v.index], w, "REPLACE")

# the belt drawn in: a shape key pulls the belt line in to the waist over the first frames
cloth.shape_key_add(name="Basis")
cinch = cloth.shape_key_add(name="cinch")
for v in me.vertices:
    x, y, z = v.co
    k = max(0.0, 1.0 - abs(z - BELT) / 0.012)
    if k > 0:
        a = math.atan2(x, -(y - 0.01))
        r_belt = body_radius(a, BELT) + 0.007
        d = Vector((x, y - 0.01, 0.0))
        tgt = d.normalized() * r_belt
        cinch.data[v.index].co = Vector((tgt.x, tgt.y + 0.01, z)) * k + v.co * (1 - k)
cinch.value = 0.0
cinch.keyframe_insert("value", frame=1)
cinch.value = 1.0
cinch.keyframe_insert("value", frame=14)

mod = cloth.modifiers.new("cloth", "CLOTH")
cs = mod.settings
cs.quality = 10
cs.mass = 0.25
cs.tension_stiffness = 20
cs.compression_stiffness = 20
cs.shear_stiffness = 8
cs.bending_stiffness = 0.6
cs.air_damping = 1.5
cs.vertex_group_mass = "pin"
cs.pin_stiffness = 1.0
mod.collision_settings.use_collision = True
mod.collision_settings.distance_min = 0.004
mod.collision_settings.use_self_collision = True
mod.collision_settings.self_distance_min = 0.003
mod.collision_settings.collision_quality = 3
mod.point_cache.frame_start = 1
mod.point_cache.frame_end = 70
scene.frame_start, scene.frame_end = 1, 70
for f in range(1, 71):
    scene.frame_set(f)
print("SIM done")
cloth.shape_key_clear() if hasattr(cloth, "shape_key_clear") else None
dg = bpy.context.evaluated_depsgraph_get()
ev = cloth.evaluated_get(dg)
draped = bpy.data.meshes.new_from_object(ev)
cloth.modifiers.clear()
cloth.shape_key_clear()
old = cloth.data
cloth.data = draped
bpy.data.meshes.remove(old)
bpy.data.objects.remove(col)
scene.frame_set(1)

import os  # noqa: E402
if os.environ.get("DRAPE_ONLY"):
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT.with_name("drape_test.blend")))
    raise SystemExit
# ---------------------------------------------------------------- sculpt the drape
sub = cloth.modifiers.new("sub", "SUBSURF")
sub.levels = 2
apply_all(cloth)
s = Sculpt(cloth)
s.smooth(iters=2, s=0.4)

# Accentuate the folds the drape found: push valleys in and crests out a little (a sharpen
# filter driven by the cloth's own curvature).
lap = np.zeros_like(s.co)
np.add.at(lap, s.edges[:, 0], s.co[s.edges[:, 1]])
np.add.at(lap, s.edges[:, 1], s.co[s.edges[:, 0]])
lap = lap / s.deg[:, None] - s.co
curv = np.einsum("ij,ij->i", lap, s.nrm)
s.co -= s.nrm * (np.clip(curv * 6.0, -0.004, 0.004))[:, None]
s.commit()
s.smooth(iters=1, s=0.3)

# linen over mail doesn't show the chest under it: let the cloth bridge the hollows there
s.smooth(iters=8, s=0.5, where=lambda c: np.clip((c[:, 2] - Z(1.13)) / 0.05, 0, 1) * np.clip((Z(1.43) - c[:, 2]) / 0.03, 0, 1))
# drag folds from the shoulder straps toward the armholes and down the chest
for x in (1, -1):
    for k in range(3):
        s.crease([(0.08 * x, -0.12, Z(1.44) - 0.01 * k), (0.15 * x, -0.13 + 0.005 * k, Z(1.33) - 0.03 * k)],
                 0.012, 0.0025, pinch=0.4, facing=(0, -1, 0))
        s.crease([(0.08 * x, 0.12, Z(1.44) - 0.01 * k), (0.15 * x, 0.13, Z(1.33) - 0.03 * k)],
                 0.012, 0.0025, pinch=0.4, facing=(0, 1, 0))
# radiating creases where the belt bites, above and below it
for i in range(28):
    a = 2 * math.pi * (i + 0.3 * (i % 3)) / 28
    sa, ca = math.sin(a), -math.cos(a)
    for dz, ln in ((0.012, 0.05 + 0.02 * (i % 3)), (-0.012, -0.07 - 0.03 * (i % 2))):
        p0 = (sa * 0.2, ca * 0.16 + 0.01, BELT + dz)
        p1 = (sa * 0.21, ca * 0.17 + 0.01, BELT + dz + ln)
        s.crease([p0, p1], 0.008, 0.002, pinch=0.5, facing=(sa, ca, 0))
# side seams
for x in (1, -1):
    s.ridge([(0.19 * x, 0.0, Z(1.22)), (0.19 * x, 0.0, Z(1.02))], 0.004, 0.0012, facing=(x, 0, 0))
s.smooth(iters=1, s=0.2)

# turned hem and slit facings: a stitched fold along every free edge
bm = bmesh.new()
bm.from_mesh(cloth.data)
edge_verts = {v.index for e in bm.edges if e.is_boundary for v in e.verts}
bm.free()
mask = np.zeros(len(s.co))
mask[list(edge_verts)] = 1.0
for _ in range(6):
    m2 = mask.copy()
    np.maximum.at(m2, s.edges[:, 0], mask[s.edges[:, 1]] * 0.8)
    np.maximum.at(m2, s.edges[:, 1], mask[s.edges[:, 0]] * 0.8)
    mask = m2
s.co += s.nrm * (mask * 0.0015)[:, None]
s.commit()

sol = cloth.modifiers.new("thick", "SOLIDIFY")
sol.thickness = 0.0025
sol.offset = -1.0
sol.use_even_offset = True
apply_all(cloth)

# ---------------------------------------------------------------- belt (sculpted leather)
bm = bmesh.new()
bm.from_mesh(cloth.data)
bm.verts.ensure_lookup_table()
src = bmesh.new()
src.from_mesh(draped) if False else None
belt_bm = bmesh.new()
# a band lifted off the cloth's outside along the belt line
outer = [f for f in bm.faces if abs(f.calc_center_median().z - BELT) < 0.019
         and f.normal.dot(Vector((f.calc_center_median().x, f.calc_center_median().y - 0.01, 0)).normalized()) > 0.3]
dup = bmesh.ops.duplicate(bm, geom=outer)
new_faces = [g for g in dup["geom"] if isinstance(g, bmesh.types.BMFace)]
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f not in new_faces], context="FACES")
for v in bm.verts:
    d = Vector((v.co.x, v.co.y - 0.01, 0)).normalized()
    v.co += d * 0.003
    v.co.z = BELT + (v.co.z - BELT) * 0.95
bm.to_mesh(me_b := bpy.data.meshes.new("Belt"))
belt = bpy.data.objects.new("Belt", me_b)
scene.collection.objects.link(belt)
sol = belt.modifiers.new("thick", "SOLIDIFY")
sol.thickness = 0.005
sol.offset = 1.0
sub = belt.modifiers.new("sub", "SUBSURF")
sub.levels = 1
apply_all(belt)
bs = Sculpt(belt)
bs.smooth(iters=2, s=0.4)
# stitching grooves along both edges, worn creases across
for dz in (-0.013, 0.013):
    ring = [(0.24 * math.sin(2 * math.pi * i / 64), -0.2 * math.cos(2 * math.pi * i / 64) + 0.01, BELT + dz)
            for i in range(65)]
    bs.crease(ring, 0.004, 0.0008, pinch=0.2)
bs.dents(60, (0.004, 0.012), (0.0004, 0.001), seed=4)

# buckle: an iron D-ring and tongue, sculpted from a skin base at the front, a little to his left
from sculpt import skin_base  # noqa: E402
fy = min(v.co.y for v in belt.data.vertices if abs(v.co.x - 0.03) < 0.01) - 0.003
bk = []
for i in range(13):
    a = math.pi * i / 12
    bk.append(((0.03 + 0.026 * math.sin(a) * 0.0 + 0.0, fy - 0.002, BELT + 0.024 * math.cos(a)), (0.0038, 0.0038)))
pts = [(0.012 + 0.03 * math.sin(math.pi * i / 12), fy - 0.002, BELT + 0.024 * math.cos(math.pi * i / 12)) for i in range(13)]
bar = [(0.012, fy - 0.002, BELT + 0.024 - 0.048 * k / 4) for k in range(5)]
nodes = [(p, (0.0035, 0.0035)) for p in pts] + [(p, (0.0035, 0.0035)) for p in bar]
edges = [(i, i + 1) for i in range(12)] + [(13 + k, 14 + k) for k in range(4)]
buckle = skin_base("Buckle", nodes, edges, voxel=0.0015, smooth_iters=2)
tongue = skin_base("Tongue", [((0.012, fy - 0.004, BELT), (0.0025, 0.002)), ((0.04, fy - 0.006, BELT), (0.0022, 0.002))],
                   [(0, 1)], voxel=0.0015, smooth_iters=1)
for o in (tongue,):
    o.select_set(True)
for o in bpy.context.view_layer.objects:
    o.select_set(o in (buckle, tongue))
bpy.context.view_layer.objects.active = buckle
bpy.ops.object.join()
Sculpt(buckle).dents(12, (0.002, 0.004), (0.0003, 0.0007), seed=9)

# ---------------------------------------------------------------- the cross, sewn on
# Orthodox cross after references/orthodox-cross: short top bar, long main bar and the foot bar
# slanting up to the viewer's left (his right, -X). Built flat as a fine grid of cloth, projected
# onto the front of the draped surcoat, so it rides every fold.
H = 0.28
TOP = Z(1.37)
T = 0.12 * H


def inside_cross(x, z):
    d = TOP - z                          # depth below the top
    if abs(x) <= T / 2 and 0 <= d <= H:
        return True
    if abs(d - 0.13 * H) <= T * 0.45 and abs(x) <= 0.22 * H:
        return True
    if abs(d - 0.32 * H) <= T / 2 and abs(x) <= 0.42 * H:
        return True
    if abs(x) <= 0.25 * H:
        # foot bar: centre at 0.76 H, rising toward -X (his right, the viewer's left)
        dc = 0.76 * H + (x / (0.25 * H)) * 0.1 * H
        if abs(d - dc) <= T * 0.45:
            return True
    return False


STEP = 0.0025
xs = np.arange(-0.13, 0.13 + 1e-9, STEP)
zs = np.arange(TOP - H - 0.01, TOP + 0.01, STEP)
cv, cf, idx = [], [], {}
for i, x in enumerate(xs):
    for j, z in enumerate(zs):
        idx[(i, j)] = len(cv)
        cv.append((x, -0.5, z))
for i in range(len(xs) - 1):
    for j in range(len(zs) - 1):
        cx, cz = (xs[i] + xs[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
        if inside_cross(cx, cz):
            cf.append((idx[(i, j)], idx[(i + 1, j)], idx[(i + 1, j + 1)], idx[(i, j + 1)]))
cme = bpy.data.meshes.new("CrossPatch")
cme.from_pydata(cv, [], cf)
patch = bpy.data.objects.new("CrossPatch", cme)
scene.collection.objects.link(patch)
cbm = bmesh.new()
cbm.from_mesh(cme)
bmesh.ops.delete(cbm, geom=[v for v in cbm.verts if not v.link_faces], context="VERTS")
cbm.to_mesh(cme)
sw = patch.modifiers.new("wrap", "SHRINKWRAP")
sw.target = cloth
sw.wrap_method = "PROJECT"
sw.use_project_y = True
sw.use_negative_direction = True
sw.use_positive_direction = True
sw.wrap_mode = "OUTSIDE_SURFACE"
sw.offset = 0.0008
so = patch.modifiers.new("thick", "SOLIDIFY")
so.thickness = 0.0012
so.offset = 1.0
apply_all(patch)

bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
print("SURCOAT verts", len(cloth.data.vertices), "belt", len(belt.data.vertices), "cross", len(patch.data.vertices))
