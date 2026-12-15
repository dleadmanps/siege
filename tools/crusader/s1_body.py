"""Stage 1: the man in mail, modelled around a real human base.

Base: "Rigged Man basemesh" by abdoubouam (BlendSwap #20895, CC0; assets_src/crusader/base/), a
sculpted male body with Rigify weights. Its sculpt (multires) is applied, it is scaled so his head
fits the great helm (about 1.79 m), and posed from its A-pose to the soldier's stance (arms down
at his sides, legs straight) with its own skin weights. His bare hands come off (the gauntlets
replace them). Then the padded gambeson and mail hauberk are built over him: the body grown out
by the padding, fused into one sculptable volume, the coif's cape over the shoulders and the
heavy folds of the mail at the elbows, armpits, belly and the backs of the knees sculpted in.
The joints of the posed body are written to assets_src/crusader/joints.json for later stages.

    blender -b --factory-startup --python tools/crusader/s1_body.py
Writes assets_src/crusader/body.blend (objects "Mail" and "Man").
"""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sculpt import Sculpt, apply_all, remesh, skin_base  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets_src/crusader/body.blend"
BASE = ROOT / "assets_src/crusader/base/man_rigged.blend"
CURL_SIGN = {"L": -1.0, "R": -1.0}   # flexion toward the palm
EYE_X, EYE_Y, EYE_Z_ABS = 0.033, -0.0995, 1.643   # his eye sockets, measured on the posed man
K = 0.94                      # his scale: a 1.78 m man

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
with bpy.data.libraries.load(str(BASE), link=False) as (src, dst):
    dst.objects = ["Basemesh_FullbodyMale", "rig"]
man, src_rig = dst.objects
scene.collection.objects.link(man)
scene.collection.objects.link(src_rig)
src_rig.data.pose_position = "REST"

# deform bones, rest pose, in world space at his new scale
REST = {b.name: (src_rig.matrix_world @ b.head_local * K, src_rig.matrix_world @ b.tail_local * K,
                 (src_rig.matrix_world.to_3x3() @ b.matrix_local.to_3x3()))
        for b in src_rig.data.bones if b.use_deform}

# ---------------------------------------------------------------- his sculpted body, in rest pose, scaled
mw = man.matrix_world.copy()
man.parent = None
man.matrix_world = mw
for m in list(man.modifiers):
    if m.type != "MULTIRES":
        man.modifiers.remove(m)
mr = next(m for m in man.modifiers if m.type == "MULTIRES")
mr.levels = mr.render_levels = mr.total_levels
apply_all(man)
man.data.transform(Matrix.Scale(K, 4) @ man.matrix_world)
man.matrix_world = Matrix.Identity(4)
bpy.data.objects.remove(src_rig)

# ---------------------------------------------------------------- pose him: arms down, legs straight
arm_d = bpy.data.armatures.new("PoseRig")
prig = bpy.data.objects.new("PoseRig", arm_d)
scene.collection.objects.link(prig)
bpy.context.view_layer.objects.active = prig
bpy.ops.object.mode_set(mode="EDIT")


def parent_of(n):
    for s in (".L", ".R"):
        if s in n:
            side = s
            break
    else:
        side = None
    chains = [("DEF-upper_arm{s}.01", "DEF-shoulder{s}"), ("DEF-upper_arm{s}.02", "DEF-upper_arm{s}.01"),
              ("DEF-forearm{s}.01", "DEF-upper_arm{s}.02"), ("DEF-forearm{s}.02", "DEF-forearm{s}.01"),
              ("DEF-hand{s}", "DEF-forearm{s}.02"), ("DEF-thigh{s}.02", "DEF-thigh{s}.01"),
              ("DEF-shin{s}.01", "DEF-thigh{s}.02"), ("DEF-shin{s}.02", "DEF-shin{s}.01"),
              ("DEF-foot{s}", "DEF-shin{s}.02"), ("DEF-toe{s}", "DEF-foot{s}")]
    if side:
        for c, p in chains:
            if n == c.format(s=side):
                return p.format(s=side)
        for k in ("finger_index", "finger_middle", "finger_ring", "finger_pinky", "thumb"):
            if n.startswith(f"DEF-{k}."):
                seq = [f"DEF-{k}.01{side}.01", f"DEF-{k}.01{side}.02", f"DEF-{k}.02{side}", f"DEF-{k}.03{side}"]
                if n in seq and seq.index(n) > 0:
                    return seq[seq.index(n) - 1]
                return "DEF-hand" + side
        if "palm" in n:
            return "DEF-hand" + side
    return None


for n, (h, t, r) in REST.items():
    eb = arm_d.edit_bones.new(n)
    eb.head, eb.tail = h, t
    eb.align_roll(r.col[2])
for n in REST:
    p = parent_of(n)
    if p and p in arm_d.edit_bones:
        arm_d.edit_bones[n].parent = arm_d.edit_bones[p]
bpy.ops.object.mode_set(mode="OBJECT")
# The base's hand weights are rough ("basic weight painting"): good enough to swing the arm, not to
# close the fingers. Re-weight each hand from its own bones: every vertex goes to the nearest
# finger/thumb/palm segments with a sharp falloff (so neighbouring fingers stay apart), scaled to
# the share the hand had at that vertex, so the wrist still blends into the forearm.
HAND_KEYS = ("DEF-hand", "DEF-palm", "DEF-finger", "DEF-thumb")
mco = np.array([v.co for v in man.data.vertices])
for side in (".L", ".R"):
    hb = [n for n in REST if n.startswith(HAND_KEYS) and side in n]
    gi = {n: man.vertex_groups[n].index for n in hb if n in man.vertex_groups}
    share = np.zeros(len(mco))
    for v in man.data.vertices:
        share[v.index] = sum(g.weight for g in v.groups if g.group in gi.values())
    idx = np.nonzero(share > 1e-3)[0]
    P = mco[idx]
    D = []
    for n in gi:
        h, t = np.array(REST[n][0]), np.array(REST[n][1])
        ab = t - h
        u = np.clip(((P - h) @ ab) / (ab @ ab), 0, 1)
        D.append(np.linalg.norm(P - (h + u[:, None] * ab), axis=1))
    D = np.array(D)                                         # bones x verts
    W = 1.0 / (D + 0.003) ** 7
    W[W < W.max(0, keepdims=True) * 0.02] = 0.0
    W = W / W.sum(0, keepdims=True) * share[idx][None, :]
    for k, n in enumerate(gi):
        vg = man.vertex_groups[n]
        vg.remove(idx.tolist())
        for j in np.nonzero(W[k] > 1e-4)[0]:
            vg.add([int(idx[j])], float(W[k, j]), "REPLACE")
    print("REWEIGHT", side, len(idx), "verts over", len(gi), "bones")

am = man.modifiers.new("pose", "ARMATURE")
am.object = prig

bpy.ops.object.mode_set(mode="POSE")
AIM = {}
for s, x in (("L", 1), ("R", -1)):
    AIM[f"DEF-upper_arm.{s}.01"] = Vector((0.42 * x, 0.04, -1))
    AIM[f"DEF-upper_arm.{s}.02"] = Vector((0.42 * x, 0.04, -1))
    AIM[f"DEF-forearm.{s}.01"] = Vector((0.1 * x, -0.12, -1))
    AIM[f"DEF-forearm.{s}.02"] = Vector((0.1 * x, -0.12, -1))
    AIM[f"DEF-hand.{s}"] = Vector((0.03 * x, -0.2, -1))
    AIM[f"DEF-thigh.{s}.01"] = Vector((0.03 * x, -0.01, -1))
    AIM[f"DEF-thigh.{s}.02"] = Vector((0.0, -0.01, -1))
    AIM[f"DEF-shin.{s}.01"] = Vector((0.0, 0.06, -1))
    AIM[f"DEF-shin.{s}.02"] = Vector((0.0, 0.06, -1))
# his right arm holds the spear at guard: elbow at his side, forearm forward, the fist upright so
# the shaft stands through it, butt grounded beside his right foot
AIM["DEF-upper_arm.R.01"] = AIM["DEF-upper_arm.R.02"] = Vector((-0.3, -0.12, -1))
AIM["DEF-forearm.R.01"] = AIM["DEF-forearm.R.02"] = Vector((-0.12, -1, 0.08))
AIM["DEF-hand.R"] = Vector((-0.05, -1, 0.05))
order = ["upper_arm.{s}.01", "upper_arm.{s}.02", "forearm.{s}.01", "forearm.{s}.02", "hand.{s}",
         "thigh.{s}.01", "thigh.{s}.02", "shin.{s}.01", "shin.{s}.02"]
# the forearm turns the hand (pronation/supination): a twist about the arm's own axis, shared out
# along the forearm the way the radius rolls over the ulna, a little in the upper arm and hand
TWIST_SHARE = {}


def pose_chain(s, twist=0.0, only_arm=False):
    for o in order[:5] if only_arm else order:
        n = "DEF-" + o.format(s=s)
        pb = prig.pose.bones[n]
        bpy.context.view_layer.update()
        head = pb.head.copy()                       # where its parent has carried it
        rest = pb.bone.matrix_local.to_3x3()
        aim = AIM[n].normalized()
        q = rest.col[1].rotation_difference(aim)
        tw = Matrix.Rotation(twist * TWIST_SHARE.get(o, 0.0), 3, aim)
        pb.matrix = Matrix.Translation(head) @ (tw @ q.to_matrix() @ rest).to_4x4()
    bpy.context.view_layer.update()


for s in ("L", "R"):
    pose_chain(s)
# his hands close: the right in a grip round the spear shaft, the left loosely curled. Knuckle,
# middle and end joints of each finger bend toward the palm; then the thumb is set by a small search
# for the pose that lays its tip over the curled index and middle fingers.
CURL = {"R": (0.9, 1.2, 0.8), "L": (0.5, 0.7, 0.5)}
def curl(s_, sign, c1, c2, c3):
    for k in ("finger_index", "finger_middle", "finger_ring", "finger_pinky"):
        for n, a in ((f"DEF-{k}.01.{s_}.01", c1), (f"DEF-{k}.02.{s_}", c2), (f"DEF-{k}.03.{s_}", c3)):
            if n in prig.pose.bones:
                pb = prig.pose.bones[n]
                pb.rotation_mode = "XYZ"
                pb.rotation_euler.x = a * sign
    bpy.context.view_layer.update()


for s_, (c1, c2, c3) in CURL.items():
    pbs = prig.pose.bones
    # which way is flexion? a closing hand brings the fingertips in to the ball of the thumb
    near = {}
    for sign in (-1.0, 1.0):
        curl(s_, sign, c1, c2, c3)
        tip = sum((pbs[f"DEF-{k}.03.{s_}"].tail for k in ("finger_index", "finger_middle", "finger_ring")), Vector()) / 3
        near[sign] = (tip - pbs[f"DEF-thumb.01.{s_}.01"].head).length
    CURL_SIGN[s_] = min(near, key=near.get)
    curl(s_, CURL_SIGN[s_], c1, c2, c3)
    print("CURL", s_, "sign", CURL_SIGN[s_], {k: round(v, 3) for k, v in near.items()})
    target = (pbs[f"DEF-finger_index.02.{s_}"].tail + pbs[f"DEF-finger_middle.02.{s_}"].tail) / 2
    t1, t2, t3 = (pbs[f"DEF-thumb.01.{s_}.01"], pbs[f"DEF-thumb.02.{s_}"], pbs[f"DEF-thumb.03.{s_}"])
    for pb in (t1, t2, t3):
        pb.rotation_mode = "XYZ"
    best = None
    for rx in np.linspace(-0.4, 0.4, 5):
        for rz in np.linspace(-0.4, 0.4, 5):
            for r2 in (0.0, 0.4, 0.8):
                t1.rotation_euler = (rx, 0.0, rz)
                t2.rotation_euler.x = t3.rotation_euler.x = r2 * CURL_SIGN[s_]
                bpy.context.view_layer.update()
                d = (t3.tail - target).length
                if best is None or d < best[0]:
                    best = (d, rx, rz, r2)
    t1.rotation_euler = (best[1], 0.0, best[2])
    t2.rotation_euler.x = t3.rotation_euler.x = best[3] * CURL_SIGN[s_]
    print("THUMB", s_, [round(x, 2) for x in best])
bpy.context.view_layer.update()
bpy.ops.object.mode_set(mode="OBJECT")

J = {}
pb = prig.pose.bones
for s in ("L", "R"):
    J[f"shoulder.{s}"] = pb[f"DEF-upper_arm.{s}.01"].head.copy()
    J[f"elbow.{s}"] = pb[f"DEF-forearm.{s}.01"].head.copy()
    J[f"wrist.{s}"] = pb[f"DEF-hand.{s}"].head.copy()
    J[f"hand_tip.{s}"] = pb[f"DEF-hand.{s}"].tail.copy()
    J[f"hip.{s}"] = pb[f"DEF-thigh.{s}.01"].head.copy()
    J[f"knee.{s}"] = pb[f"DEF-shin.{s}.01"].head.copy()
    J[f"ankle.{s}"] = pb[f"DEF-foot.{s}"].head.copy()
    J[f"toe.{s}"] = pb[f"DEF-toe.{s}"].tail.copy()
J["pelvis"] = (pb["DEF-thigh.L.01"].head + pb["DEF-thigh.R.01"].head) / 2
J["spine"] = pb["DEF-spine"].head.copy()
J["chest"] = pb["DEF-spine"].tail.copy()
J["neck"] = pb["DEF-neck"].head.copy()
J["head"] = pb["DEF-head"].head.copy()
J["head_top"] = pb["DEF-head"].tail.copy()
for s in ("L", "R"):
    ks = ("finger_index", "finger_middle", "finger_ring")
    tips = sum((pb[f"DEF-{k}.02.{s}"].tail for k in ks), Vector()) / 3
    roots = sum((pb[f"DEF-{k}.01.{s}.01"].head for k in ks), Vector()) / 3
    J[f"grip.{s}"] = (tips + roots) / 2                     # the hollow inside his curled fingers
    J[f"web.{s}"] = (pb[f"DEF-thumb.01.{s}.01"].head + pb[f"DEF-finger_index.01.{s}.01"].head) / 2
(ROOT / "assets_src/crusader/joints.json").write_text(json.dumps({k: list(v) for k, v in J.items()}, indent=1))
print("JOINTS", {k: tuple(round(c, 3) for c in v) for k, v in J.items()})

apply_all(man)
bpy.data.objects.remove(prig)
man.name = "Man"
# the skin between thumb and forefinger creases sharply in the grip: relax it
hs = Sculpt(man)
for s in ("L", "R"):
    hs.smooth(center=tuple(J[f"web.{s}"]), r=0.03, iters=6, s=0.5)

# The applied multires leaves a few runaway vertices (spikes at the mouth corners): pull every vertex
# that stands far off its neighbours' average back into the surface.
ev = np.empty(len(man.data.edges) * 2, np.int64)
man.data.edges.foreach_get("vertices", ev)
ev = ev.reshape(-1, 2)
mco = np.empty(len(man.data.vertices) * 3)
man.data.vertices.foreach_get("co", mco)
mco = mco.reshape(-1, 3)
deg = np.bincount(ev.ravel(), minlength=len(mco)).astype(float)
for _ in range(4):
    acc = np.zeros_like(mco)
    np.add.at(acc, ev[:, 0], mco[ev[:, 1]])
    np.add.at(acc, ev[:, 1], mco[ev[:, 0]])
    avg = acc / np.maximum(deg, 1)[:, None]
    bad = np.linalg.norm(mco - avg, axis=1) > 0.006
    mco[bad] = avg[bad]
print("DESPIKED", int(bad.sum()))
man.data.vertices.foreach_set("co", mco.ravel())
man.data.update()


# ---------------------------------------------------------------- the padded, mailed layer over him
ob = man.copy()
ob.data = man.data.copy()
ob.name = "Mail"
scene.collection.objects.link(ob)
ob.vertex_groups.clear()
s = Sculpt(ob)
# grow the gambeson and mail out from the skin: thick on the body, thin on the head (it's in the helm)
z = s.co[:, 2]
pad = np.where(z > J["neck"].z + 0.06, 0.004, np.where(z > J["neck"].z - 0.03, 0.009, 0.016))
for _ in range(3):
    s.co += s.nrm * (pad / 3.0)[:, None]
    s.commit()
    s.smooth(iters=2, s=0.4)
remesh(ob, 0.005)
# off with the bare hands just past the wrist (the gauntleted fists take their place), then cap the cut
import bmesh  # noqa: E402
bm = bmesh.new()
bm.from_mesh(ob.data)
cut = []
for side in ("L", "R"):
    W, E = J[f"wrist.{side}"], J[f"elbow.{side}"]
    d = (W - E).normalized()
    for v in bm.verts:
        r = v.co - W
        along = r.dot(d)
        if along > -0.012 and (r - d * along).length < 0.09 + 0.15 * max(0.0, along):
            cut.append(v)
bmesh.ops.delete(bm, geom=list(set(cut)), context="VERTS")
bmesh.ops.holes_fill(bm, edges=bm.edges, sides=0)
bm.to_mesh(ob.data)
bm.free()
remesh(ob, 0.004)
s = Sculpt(ob)
s.smooth(iters=2, s=0.4)

FRONT = (0, -1, 0)
BACK = (0, 1, 0)


def both(fn, *pts_and_args, **kw):
    """Run a stroke on his left and, mirrored, on his right (symmetry X)."""
    fn(*pts_and_args, **kw)
    mir = []
    for a in pts_and_args:
        if isinstance(a, list) and a and isinstance(a[0], tuple):
            mir.append([(-p[0], p[1], p[2]) for p in a])
        elif isinstance(a, tuple) and len(a) == 3 and not kw.get("_noflip"):
            mir.append((-a[0], a[1], a[2]))
        else:
            mir.append(a)
    kw2 = dict(kw)
    for k in ("facing", "direction", "normal", "delta"):
        if k in kw2 and kw2[k] is not None:
            v = kw2[k]
            kw2[k] = (-v[0], v[1], v[2])
    fn(*mir, **kw2)


# Coif: the mail hood comes down from under the helm and spreads in a short cape over the
# shoulders; its lower edge stands proud of the hauberk.
NZ, SZ = J["neck"].z, J["shoulder.L"].z
SW = J["shoulder.L"].x
s.scale_region((0, J["neck"].y, NZ + 0.02), 0.11, (1.2, 1.2, 1.0), where=lambda c: (c[:, 2] > NZ - 0.03).astype(float))
s.inflate((0, J["neck"].y, NZ), 0.17, 0.010, where=lambda c: (c[:, 2] > SZ - 0.03).astype(float))
coif_edge = []
for i in range(73):
    a = 2 * math.pi * i / 72
    x, y = (SW + 0.035) * math.sin(a), -0.165 * math.cos(a) + J["neck"].y
    z = SZ - 0.045 + 0.03 * math.cos(a) - 0.02 * abs(math.sin(a))
    coif_edge.append((x, y, z))
s.ridge(coif_edge, 0.018, 0.006, pinch=0.2)
s.crease([(p[0] * 1.02, p[1] * 1.02, p[2] - 0.014) for p in coif_edge], 0.012, 0.004, pinch=0.3)

# ---------------------------------------------------------------- mail folds
# Mail is heavy and loose: it sags in broad soft folds wherever a joint closes.
for side, x in (("L", 1), ("R", -1)):
    E, W, Sh, Kn, A = J[f"elbow.{side}"], J[f"wrist.{side}"], J[f"shoulder.{side}"], J[f"knee.{side}"], J[f"ankle.{side}"]
    # inside of the elbow: three bunched rings
    for dz in (-0.03, 0.0, 0.03):
        s.crease([(E.x - 0.028 * x, E.y - 0.06, E.z + dz - 0.01), (E.x, E.y - 0.065, E.z + dz),
                  (E.x + 0.027 * x, E.y - 0.05, E.z + dz + 0.01)], 0.016, 0.005, facing=FRONT)
    # armpit: diagonal drag from the chest into the sleeve
    for fy in (-1, 1):
        s.crease([(Sh.x - 0.04 * x, Sh.y + 0.09 * fy, Sh.z - 0.08), (Sh.x, Sh.y + 0.06 * fy, Sh.z - 0.15)],
                 0.016, 0.004, facing=(x, fy, 0))
    # the sleeve sagging over the wrist (where the gauntlet cuff goes)
    s.ridge([(W.x + 0.045, W.y + 0.02, W.z + 0.04), (W.x, W.y - 0.045, W.z + 0.045), (W.x - 0.045, W.y + 0.02, W.z + 0.04)],
            0.012, 0.003, facing=FRONT)
    # back of the knee
    for dz in (-0.025, 0.0, 0.025):
        s.crease([(Kn.x - 0.025 * x, Kn.y + 0.05, Kn.z + dz), (Kn.x, Kn.y + 0.055, Kn.z + 0.005 + dz),
                  (Kn.x + 0.025 * x, Kn.y + 0.05, Kn.z + dz)], 0.013, 0.004, facing=BACK)
    # chausses gathered over the instep
    s.crease([(A.x - 0.03 * x, A.y - 0.04, A.z + 0.07), (A.x, A.y - 0.07, A.z + 0.07), (A.x + 0.03 * x, A.y - 0.04, A.z + 0.07)],
             0.012, 0.003, facing=FRONT)
    # the chausse laces up the back of the leg
    H = J[f"hip.{side}"]
    s.ridge([(H.x + (Kn.x - H.x) * t, Kn.y + 0.06, H.z + (A.z + 0.05 - H.z) * t) for t in (0.2, 0.45, 0.6, 0.8, 0.95)],
            0.007, 0.0025, pinch=0.3, facing=BACK)
# the hauberk dragged across the belly by its own weight
P = J["pelvis"]
for k in range(4):
    z = P.z + 0.22 - 0.035 * k
    s.crease([(-0.12, P.y - 0.12, z), (0, P.y - 0.135, z - 0.015), (0.12, P.y - 0.12, z)], 0.02, 0.003, pinch=0.3, facing=FRONT)
s.smooth(iters=1, s=0.3)

remesh(ob, 0.004)
s = Sculpt(ob)
s.smooth(iters=1, s=0.3)
# Open his eyes: the base sculpt has the lids closed over the sockets, so cut the almond of the
# eye between them (the eyeballs set behind show through), and sharpen the lid margins.
bm = bmesh.new()
bm.from_mesh(man.data)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y < -0.08 and
                           ((abs(v.co.x) - EYE_X) / 0.0125) ** 2 + ((v.co.z - EYE_Z_ABS - 0.0015 * (abs(v.co.x) - EYE_X) / 0.0125) / 0.0052) ** 2 < 1.0],
                 context="VERTS")
# snap the cut's ragged edge onto the almond, so the lid margins run clean
for v in bm.verts:
    if v.is_boundary and v.co.y < -0.08 and abs(abs(v.co.x) - EYE_X) < 0.02 and abs(v.co.z - EYE_Z_ABS) < 0.012:
        u = (abs(v.co.x) - EYE_X) / 0.0125
        w = (v.co.z - EYE_Z_ABS - 0.0015 * u) / 0.0052
        r = math.hypot(u, w) or 1.0
        u, w = u / r, w / r
        v.co.x = math.copysign(EYE_X + u * 0.0125, v.co.x)
        v.co.z = EYE_Z_ABS + 0.0015 * u + w * 0.0052
bm.to_mesh(man.data)
bm.free()
ls = Sculpt(man)
ls.smooth(center=(EYE_X, -0.11, EYE_Z_ABS), r=0.02, iters=3, s=0.4)
ls.smooth(center=(-EYE_X, -0.11, EYE_Z_ABS), r=0.02, iters=3, s=0.4)
for x in (1, -1):
    for dz, sgn in ((0.0062, 1), (-0.0062, -1)):
        lid = [(x * (EYE_X + 0.0135 * t), -0.112, EYE_Z_ABS + dz * (1 - t * t) ** 0.5) for t in np.linspace(-1, 1, 15)]
        ls.ridge(lid, 0.004, 0.0008, pinch=0.3)

# The mail stops at his wrists (the gloved hands are his own) and the coif opens round his face.
bm = bmesh.new()
bm.from_mesh(ob.data)
cut = set()
for side in ("L", "R"):
    W, E = J[f"wrist.{side}"], J[f"elbow.{side}"]
    d = (W - E).normalized()
    for v in bm.verts:
        r = v.co - W
        along = r.dot(d)
        if along > -0.005 and (r - d * along).length < 0.09 + 0.2 * max(0.0, along):
            cut.add(v)
H = J["head"]
EYE_Z = EYE_Z_ABS
for v in bm.verts:
    c = v.co
    if c.y < H.y - 0.06 and ((c.x / 0.062) ** 2 + ((c.z - (EYE_Z - 0.035)) / 0.085) ** 2) < 1.0:
        cut.add(v)
bmesh.ops.delete(bm, geom=list(cut), context="VERTS")
bm.to_mesh(ob.data)
bm.free()

# His gloves: the hands of the man himself, in leather (material 1); his face skin is material 0.
man.data.materials.clear()
for nm in ("Skin", "Glove"):
    man.data.materials.append(bpy.data.materials.get(nm) or bpy.data.materials.new(nm))
mv = np.array([v.co for v in man.data.vertices])
glove = np.zeros(len(mv), bool)
for side in ("L", "R"):
    W, E = J[f"wrist.{side}"], J[f"elbow.{side}"]
    d = np.array((W - E).normalized())
    r = mv - np.array(W)
    along = r @ d
    glove |= (along > -0.04) & (np.linalg.norm(r - np.outer(along, d), axis=1) < 0.12 + 0.2 * np.maximum(along, 0))
pidx = np.array([p.vertices[0] for p in man.data.polygons])
man.data.polygons.foreach_set("material_index", glove[pidx].astype(np.int32))
# a glove's cuff rolled over the end of the mail sleeve
gs = Sculpt(man)
for side in ("L", "R"):
    W, E = J[f"wrist.{side}"], J[f"elbow.{side}"]
    d = (W - E).normalized()
    ring = []
    for i in range(25):
        a = 2 * math.pi * i / 24
        u = d.orthogonal().normalized()
        w = d.cross(u)
        ring.append(tuple(W - d * 0.03 + (u * math.cos(a) + w * math.sin(a)) * 0.03))
    gs.ridge(ring, 0.02, 0.004, pinch=0.2)

# Eyes, so he looks out through the helm's sights: sculpted eyeballs set in his sockets, the
# cornea bulging over a dark iris (material 1 = iris/pupil, 0 = white).
EYES = []
for x in (1, -1):
    c = Vector((EYE_X * x, EYE_Y, EYE_Z_ABS))
    eye = skin_base(f"Eye.{'L' if x > 0 else 'R'}", [(c + Vector((0, 0.0075, 0)), (0.0085, 0.0085)), (c, (0.0118, 0.0118)),
                                                    (c - Vector((0, 0.0075, 0)), (0.0085, 0.0085))], [(0, 1), (1, 2)], 0.0008)
    es = Sculpt(eye)                                              # round it out into a ball
    d = np.array([v.co for v in eye.data.vertices]) - np.array(c)
    es.co = np.array(c) + d / np.linalg.norm(d, axis=1)[:, None] * 0.0118
    es.commit()
    es = Sculpt(eye)
    front = c + Vector((0, -0.0118, 0))
    es.inflate(tuple(front), 0.007, 0.0012)                      # the cornea
    ring = [tuple(c + Vector((0.0062 * math.cos(a), -0.0098, 0.0062 * math.sin(a)))) for a in np.linspace(0, 2 * math.pi, 25)]
    es.crease(ring, 0.0015, 0.0004, pinch=0.2)                    # the limbus
    for nm in ("EyeWhite", "Iris"):
        eye.data.materials.append(bpy.data.materials.get(nm) or bpy.data.materials.new(nm))
    ec = np.array([v.co for v in eye.data.vertices])
    iris = ((ec - np.array(c)) / 0.0118) @ np.array((0, -1.0, 0)) > 0.83
    eidx = np.array([p.vertices[0] for p in eye.data.polygons])
    eye.data.polygons.foreach_set("material_index", iris[eidx].astype(np.int32))
    for p_ in eye.data.polygons:
        p_.use_smooth = True
    EYES.append(eye)
J["eye.L"], J["eye.R"] = Vector((EYE_X, EYE_Y, EYE_Z_ABS)), Vector((-EYE_X, EYE_Y, EYE_Z_ABS))
(ROOT / "assets_src/crusader/joints.json").write_text(json.dumps({k: list(v) for k, v in J.items()}, indent=1))

OUT.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
print("BODY verts", len(ob.data.vertices))
