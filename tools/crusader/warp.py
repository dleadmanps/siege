"""Retargeting the outfit stages to the real man.

The surcoat, armour and prop stages were written against the first, hand-sculpted body (its
skeleton is OLD below). Rather than re-measure every cut and stroke, each stage now:

    to_old(objs)     carries the real man (body.blend) into that old frame, bone by bone,
    ...              runs its cuts, drapes and strokes exactly as written, on HIS surface,
    to_new(objs)     carries everything it made back onto him,
    fit_out(objs)    and pushes any vertex that ended up inside him back out through his mail.

The warp is linear-blend skinning between the two skeletons: each bone maps its old segment onto
the new one (rotate the axis, stretch along it), and a point blends the bones near it.
"""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from joints import J

OLD = {
    "Hips": ((0, 0, 0.93), (0, 0, 1.05)),
    "Spine": ((0, 0, 1.05), (0, 0, 1.25)),
    "Chest": ((0, 0, 1.25), (0, 0, 1.47)),
    "Neck": ((0, 0, 1.47), (0, 0, 1.58)),
    "Head": ((0, 0, 1.58), (0, 0, 1.83)),
}
for _s, _x in (("L", 1.0), ("R", -1.0)):
    OLD.update({
        f"UpperArm.{_s}": ((0.2 * _x, 0, 1.44), (0.248 * _x, 0.012, 1.165)),
        f"ForeArm.{_s}": ((0.248 * _x, 0.012, 1.165), (0.265 * _x, -0.018, 0.935)),
        f"Hand.{_s}": ((0.265 * _x, -0.018, 0.935), (0.268 * _x, -0.04, 0.83)),
        f"Thigh.{_s}": ((0.095 * _x, 0, 0.93), (0.1 * _x, -0.005, 0.5)),
        f"Shin.{_s}": ((0.1 * _x, -0.005, 0.5), (0.1 * _x, 0.02, 0.09)),
        f"Foot.{_s}": ((0.1 * _x, 0.02, 0.09), (0.1 * _x, -0.13, 0.025)),
    })


def _v(k):
    return tuple(J[k])


NEW = {
    "Hips": (_v("pelvis"), _v("spine")),
    "Spine": (_v("spine"), _v("chest")),
    "Chest": (_v("chest"), _v("neck")),
    "Neck": (_v("neck"), _v("head")),
    "Head": (_v("head"), _v("head_top")),
}
for _s in ("L", "R"):
    NEW.update({
        f"UpperArm.{_s}": (_v(f"shoulder.{_s}"), _v(f"elbow.{_s}")),
        f"ForeArm.{_s}": (_v(f"elbow.{_s}"), _v(f"wrist.{_s}")),
        f"Hand.{_s}": (_v(f"wrist.{_s}"), _v(f"hand_tip.{_s}")),
        f"Thigh.{_s}": (_v(f"hip.{_s}"), _v(f"knee.{_s}")),
        f"Shin.{_s}": (_v(f"knee.{_s}"), _v(f"ankle.{_s}")),
        f"Foot.{_s}": (_v(f"ankle.{_s}"), _v(f"toe.{_s}")),
    })
NAMES = list(OLD)
# the head is a rigid ball: no stretch along the bone, the helm and coif keep their shape
RIGID = {"Head"}


def _seg_dist(p, h, t):
    ab = t - h
    u = np.clip(((p - h) @ ab) / (ab @ ab), 0.0, 1.0)
    return np.linalg.norm(p - (h + u[:, None] * ab), axis=1)


# each bone is a thick limb, not a line: a point on the side of his chest is on the chest, even
# though the upper arm's centreline is nearer than his spine
RADIUS = {"Hips": 0.15, "Spine": 0.14, "Chest": 0.15, "Neck": 0.06, "Head": 0.1, "UpperArm": 0.05,
          "ForeArm": 0.04, "Hand": 0.03, "Thigh": 0.08, "Shin": 0.05, "Foot": 0.04}


def _weights(p, src):
    w = np.zeros((len(p), len(NAMES)))
    for i, n in enumerate(NAMES):
        h, t = (np.array(v, float) for v in src[n])
        d = np.maximum(_seg_dist(p, h, t) - RADIUS[n.split(".")[0]], 0.0)
        wi = 1.0 / (d + 0.004) ** 6
        # a limb only claims its own side
        if n.endswith(".L"):
            wi *= p[:, 0] > 0.01
        elif n.endswith(".R"):
            wi *= p[:, 0] < -0.01
        w[:, i] = wi
    return w / w.sum(1, keepdims=True)


def _bone_map(n, src, dst):
    hs, ts = (Vector(v) for v in src[n])
    hd, td = (Vector(v) for v in dst[n])
    a_s, a_d = (ts - hs), (td - hd)
    q = a_s.normalized().rotation_difference(a_d.normalized()).to_matrix()
    k = 1.0 if n in RIGID else a_d.length / a_s.length
    R = np.array(q)
    a = np.array(a_s.normalized())
    return np.array(hs), np.array(hd), R, a, k


def warp_points(p, src, dst):
    p = np.asarray(p, float)
    w = _weights(p, src)
    out = np.zeros_like(p)
    for i, n in enumerate(NAMES):
        hs, hd, R, a, k = _bone_map(n, src, dst)
        loc = p - hs
        along = loc @ a
        loc = loc + (k - 1.0) * along[:, None] * a[None, :]
        out += w[:, i:i + 1] * (hd + loc @ R.T)
    return out


def _apply(objs, src, dst):
    for ob in objs:
        if ob.type != "MESH" or not len(ob.data.vertices):
            continue
        mw = np.array(ob.matrix_world)
        co = np.empty(len(ob.data.vertices) * 3)
        ob.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        wco = co @ mw[:3, :3].T + mw[:3, 3]
        wco = warp_points(wco, src, dst)
        co = (wco - mw[:3, 3]) @ np.linalg.inv(mw[:3, :3]).T
        ob.data.vertices.foreach_set("co", co.ravel())
        ob.data.update()


def to_old(objs):
    _apply(objs, NEW, OLD)


def to_new(objs):
    _apply(objs, OLD, NEW)


def point_to_new(p):
    return Vector(warp_points([tuple(p)], OLD, NEW)[0])


def fit_out(objs, body, clear=0.002):
    """Push vertices that sank into the body back out along its surface normal (body: mesh object)."""
    bm_co = [body.matrix_world @ v.co for v in body.data.vertices]
    bvh = BVHTree.FromPolygons(bm_co, [tuple(p.vertices) for p in body.data.polygons])
    moved = 0
    for ob in objs:
        if ob.type != "MESH":
            continue
        mw, mi = ob.matrix_world, ob.matrix_world.inverted()
        for v in ob.data.vertices:
            wp = mw @ v.co
            hit = bvh.find_nearest(wp)
            if hit[0] is None:
                continue
            loc, nrm = hit[0], hit[1]
            depth = (wp - loc).dot(nrm)
            if depth < clear and (wp - loc).length < 0.05:
                v.co = mi @ (loc + nrm * clear)
                moved += 1
        ob.data.update()
    return moved
