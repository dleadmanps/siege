"""Stage 3: the great helm, sculpted (references/crusader-great-helm #1).

A head-sized volume, fused, then worked like sheet iron on a stake: the top planed flat, the
sides flattened, the face scraped into two planes meeting at a ridge down the middle; a brow band
and a rim band raised round it and a reinforcing strip down the face, with a riveted top plate.
Then it is hollowed, the eye slits and breathing holes are cut, and it is riveted and dented
from hard use.

    blender -b --factory-startup --python tools/crusader/s3_helm.py
Writes assets_src/crusader/helm.blend (object "Helm": material 0 steel, 1 the dark lining).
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
from sculpt import Sculpt, apply_all, boolean, remesh, skin_base  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets_src/crusader/helm.blend"
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

Z0, Z1 = 1.488, 1.815          # rim and crown
CY = 0.004                   # centre line (y) of the helm

helm = skin_base("Helm", [((0, CY, Z0 - 0.03), (0.113, 0.128)), ((0, CY, 1.61), (0.115, 0.13)),
                          ((0, CY, 1.74), (0.113, 0.128)), ((0, CY, Z1 + 0.035), (0.11, 0.124))],
                 [(0, 1), (1, 2), (2, 3)], voxel=0.004, smooth_iters=4)
s = Sculpt(helm)


def surface_ring(z, n=96, a0=0.0, a1=2 * math.pi, lift=0.0):
    """Points on the helm's surface at height z (raycast from the axis), for strokes."""
    bm = bmesh.new()
    bm.from_mesh(helm.data)
    bvh = BVHTree.FromBMesh(bm)
    pts = []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        d = Vector((math.sin(a), -math.cos(a), 0))
        hit = bvh.ray_cast(Vector((0, CY, z)), d, 0.5)
        if hit[0]:
            pts.append(tuple(hit[0] + hit[1] * lift))
    bm.free()
    return pts


# ---------------------------------------------------------------- planes (Flatten / Scrape)
s.flatten((0, CY, Z1 + 0.06), 0.2, (0, 0, 1), s=1.0, mode="scrape", shape="slab")     # crown above Z1 cut flat
s.flatten((0, CY, Z1), 0.2, (0, 0, 1), s=1.0, mode="scrape", shape="slab")
for x in (1, -1):                                                                     # flat cheeks
    s.flatten((0.097 * x, CY, 1.65), 0.2, (x, 0, 0), s=0.9, mode="scrape", shape="slab")
s.flatten((0, 0.112, 1.65), 0.2, (0, 1, 0), s=0.7, mode="scrape", shape="slab")       # flatter back
for x in (1, -1):                                                                     # the face: two planes, a ridge
    n = Vector((0.34 * x, -1.0, 0)).normalized()
    s.flatten((0, -0.117, 1.65), 0.25, tuple(n), s=1.0, mode="scrape", shape="slab")
# a slight taper: a touch narrower at the crown than at the rim, the face leaning back above the eyes
s.scale_region((0, CY, Z1), 0.25, (0.97, 0.97, 1.0), where=lambda c: np.clip((c[:, 2] - 1.6) / 0.2, 0, 1))
s.grab((0, -0.13, Z1), 0.12, (0, 0.008, 0))
s.smooth(iters=1, s=0.25)
# crisp the crown edge and the face ridge (planes meeting)
s.ridge(surface_ring(Z1 - 0.004, 120), 0.008, 0.0, pinch=0.5)
s.ridge([(0, -0.124, 1.51), (0, -0.121, 1.79)], 0.012, 0.001, pinch=0.5, facing=(0, -1, 0))

# ---------------------------------------------------------------- bands, strips, top plate
brow = 1.632
for z, w in ((brow, 0.016), (Z0 + 0.014, 0.014)):
    ring = surface_ring(z, 140)
    s.draw(ring, w, 0.0045, where=lambda c: (np.abs(c[:, 2] - z) < w * 0.9).astype(float))
    s.crease(surface_ring(z + w * 0.92, 140), 0.0035, 0.0012, pinch=0.4)
    s.crease(surface_ring(z - w * 0.92, 140), 0.0035, 0.0012, pinch=0.4)
# the reinforcing strip down the face, from the rim to the crown (a cross with the brow band)
strip = [(0, -0.124, Z0 + 0.02), (0, -0.123, 1.69), (0, -0.119, Z1 - 0.01)]
s.draw(strip, 0.017, 0.0042, facing=(0, -1, 0),
       where=lambda c: (np.abs(c[:, 0]) < 0.015).astype(float))
for x in (0.0155, -0.0155):
    s.crease([(x, -0.124, Z0 + 0.02), (x, -0.123, 1.69), (x, -0.119, Z1 - 0.01)], 0.003, 0.0006, facing=(0, -1, 0))
# the crown plate's lapped seam just below the top
s.crease(surface_ring(Z1 - 0.018, 140), 0.004, 0.0009, pinch=0.4)

# ---------------------------------------------------------------- rivets and hard use
rivets = []
for z, n in ((brow, 26), (Z0 + 0.014, 26), (Z1 - 0.01, 22)):
    ring = surface_ring(z, n)
    rivets += ring[:-1]
rivets += [(0, -0.124, Z0 + 0.045 + 0.041 * k) for k in range(7)]
for p in rivets:
    s.draw([p], 0.0058, 0.0038, where=lambda c: (c[:, 2] > Z0 - 0.001).astype(float))
s.dents(70, (0.008, 0.03), (0.0004, 0.0016), seed=3, where=lambda c: (c[:, 2] > Z0 + 0.004).astype(float))
s.dents(14, (0.02, 0.045), (0.0015, 0.003), seed=8, where=lambda c: (c[:, 2] > 1.68).astype(float))

# ---------------------------------------------------------------- hollow it: open the bottom, give it a wall
bm = bmesh.new()
bm.from_mesh(helm.data)
bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().z < Z0], context="FACES")
bm.to_mesh(helm.data)
bm.free()
helm.data.materials.append(bpy.data.materials.new("steel"))
helm.data.materials.append(bpy.data.materials.new("lining"))
sol = helm.modifiers.new("wall", "SOLIDIFY")
sol.thickness = 0.003
sol.offset = -1.0
sol.use_rim = True
sol.material_offset = 1
apply_all(helm)
s = Sculpt(helm)

# ---------------------------------------------------------------- eye slits and breathing holes
def cutter_box(name, center, size):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=center)   # the cutting tool, not the model
    c = bpy.context.active_object
    c.name = name
    c.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return c


for x in (1, -1):
    boolean(helm, cutter_box("slit", (0.058 * x, -0.11, 1.622), (0.078, 0.12, 0.011)))
# breathing holes on his right (-X) below the brow: the rider breathes on the side away from the lance
holes = []
for row in range(3):
    for k in range(4):
        z = 1.57 - row * 0.023
        x = -0.028 - k * 0.017 - row * 0.004
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0042, depth=0.12, vertices=12, location=(x, -0.12, z),
                                            rotation=(math.pi / 2, 0, 0))
        holes.append(bpy.context.active_object)
for h in holes[1:]:
    h.select_set(True)
bpy.context.view_layer.objects.active = holes[0]
for o in bpy.context.view_layer.objects:
    o.select_set(o in holes)
bpy.ops.object.join()
boolean(helm, holes[0])
s = Sculpt(helm)

# Fitted to the man's head (joints.json): the helm was raised round a smaller head, centred on the
# neck. His is broader at the ears, longer nose to nape, and sits forward of his neck; so it is
# widened and deepened to keep a finger of padding all round, brought forward over his face, and
# set at the height that puts the sights level with his eyes.
from joints import J  # noqa: E402
from mathutils import Matrix  # noqa: E402
FIT = (Matrix.Translation((0.0, -0.04, J["eye.L"].z - 1.622)) @
       Matrix.Diagonal((1.15, 1.08, 1.0, 1.0)))
helm.data.transform(FIT)
# his face is longer below the eyes than the old head's: the lower face plate is drawn down to
# close under his jaw
EZ = J["eye.L"].z
for v in helm.data.vertices:
    if v.co.z < EZ - 0.012:
        v.co.z = EZ - 0.012 + (v.co.z - EZ + 0.012) * 1.32
helm.data.update()
print("HELM fit eye z", round(J["eye.L"].z, 3))

bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
print("HELM verts", len(helm.data.vertices))
