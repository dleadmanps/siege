"""Stage 4: plate and gauntlets, sculpted (references/crusader-great-helm #3, the crusader harness).

Plates are made the way one makes armour on a sculpted body: the area is masked on the mail
(stage 1), extracted as a shell a little off the surface, then worked: the greaves get a crest
down the shin and rolled edges, the knee cops a raised dome and a fan crest, the sabatons
overlapping lames across the instep and a pointed toe, the spaulders four lames stepping down the
shoulder, the gauntlet cuffs a flare over the wrist. Every plate is riveted and dented. Leather
straps hold the greaves.

The fists are sculpted from a ZSphere-style base: palm and four fingers curled round the spear
shaft (the right) or closed (the left), thumb over the top, fused; then knuckles, finger lames and
the plate over the back of the hand are carved in.

    blender -b --factory-startup --python tools/crusader/s4_armour.py
Reads assets_src/crusader/body.blend; writes assets_src/crusader/armour.blend
(objects Plate.*, Strap.*). His hands are his own, gloved (s1_body.py).
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sculpt import Sculpt, apply_all, remesh, skin_base  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assets_src/crusader/body.blend"
OUT = ROOT / "assets_src/crusader/armour.blend"
bpy.ops.wm.open_mainfile(filepath=str(SRC))
scene = bpy.context.scene
body = bpy.data.objects["Mail"]
# cut in the frame the plates were laid out in, from his own mail (see warp.py)
import warp  # noqa: E402
body_real = body.data.copy()
warp.to_old([body])

SPEAR_R = 0.016
WRIST = {1: Vector((0.265, -0.018, 0.935)), -1: Vector((-0.265, -0.018, 0.935))}


def grip_centre(s):
    return Vector((0.264 * s, -0.05, 0.0))


# ---------------------------------------------------------------- mask extract
def extract(name, pred, offset, cuts=(), thick=0.0026):
    """Duplicate the mail faces that pass pred(centre, normal) as a new sheet `offset` off it."""
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bm.normal_update()
    keep = [f for f in bm.faces if pred(f.calc_center_median(), f.normal)]
    drop = [f for f in bm.faces if f not in set(keep)]
    bmesh.ops.delete(bm, geom=drop, context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    # trim to clean edges: everything on the + side of each plane goes
    for co, no in cuts:
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no,
                               clear_outer=True)
    # keep the biggest piece
    seen, best = set(), []
    for v0 in bm.verts:
        if v0 in seen:
            continue
        comp, st = [], [v0]
        seen.add(v0)
        while st:
            v = st.pop()
            comp.append(v)
            for e in v.link_edges:
                o = e.other_vert(v)
                if o not in seen:
                    seen.add(o)
                    st.append(o)
        if len(comp) > len(best):
            best = comp
    bk = set(best)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in bk], context="VERTS")
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * offset
    # relax the cut edge into a clean line (the mask followed the voxel grid)
    bnd = [v for v in bm.verts if v.is_boundary]
    for _ in range(4):
        new = {}
        for v in bnd:
            nb = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(nb) == 2:
                new[v] = v.co * 0.4 + (nb[0].co + nb[1].co) * 0.3
        for v, c in new.items():
            v.co = c
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    s = Sculpt(ob)
    s.smooth(iters=4, s=0.5)          # a plate is smoother than the mail under it
    if thick:
        # a real plate: thickened, fused to an even fine mesh with clean rounded edges
        sol = ob.modifiers.new("thick", "SOLIDIFY")
        sol.thickness = thick
        sol.offset = 1.0
        sol.use_even_offset = True
        apply_all(ob)
        remesh(ob, 0.0014)
        Sculpt(ob).smooth(iters=2, s=0.4)
    return ob


def edge_band(ob, width_steps=5):
    """0..1 per vertex: 1 on the sheet's free edge, fading inward (for rolled edges)."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    m = np.zeros(len(bm.verts))
    for e in bm.edges:
        if e.is_boundary:
            for v in e.verts:
                m[v.index] = 1.0
    bm.free()
    s = Sculpt(ob)
    for _ in range(width_steps):
        m2 = m.copy()
        np.maximum.at(m2, s.edges[:, 0], m[s.edges[:, 1]] * 0.7)
        np.maximum.at(m2, s.edges[:, 1], m[s.edges[:, 0]] * 0.7)
        m = m2
    return m


def finish_plate(ob, seed=1, dents=18, **_):
    Sculpt(ob).dents(dents, (0.006, 0.02), (0.0003, 0.0011), seed=seed)


def rivet(s, p, r=0.0042, h=0.0026):
    s.draw([p], r, h)


def nearest_on(ob, p):
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    t = BVHTree.FromBMesh(bm)
    loc = t.find_nearest(Vector(p))[0]
    bm.free()
    return tuple(loc)


plates = []
for s_, side in ((1, "L"), (-1, "R")):
    X = 0.1 * s_

    # ---- greave (schynbald): the front and sides of the shin
    g = extract(f"Plate.Greave.{side}", lambda c, n: 0.14 < c.z < 0.475 and c.x * s_ > 0.02
                and n.y < 0.5 and abs(c.x - X) < 0.09, 0.011,
                cuts=[((0, 0, 0.155), (0, 0, -1)), ((0, 0, 0.462), (0, 0, 1)), ((0, 0.012, 0), (0, 1, 0))])
    sg = Sculpt(g)
    front = [nearest_on(g, (X, -0.2, z)) for z in np.linspace(0.16, 0.455, 12)]
    sg.ridge(front, 0.02, 0.004, pinch=0.45, facing=(0, -1, 0))       # the crest down the shin
    sg.scale_region((X, -0.01, 0.16), 0.08, (1.06, 1.06, 1.0))        # flare over the instep
    for z in (0.2, 0.42):
        for dx in (-0.06, 0.06):
            rivet(sg, nearest_on(g, (X + dx * s_, -0.03, z)))
    finish_plate(g, seed=11 + s_)
    plates.append(g)

    # leather straps round the calf
    for z in (0.21, 0.41):
        st = extract(f"Strap.Greave{int(z * 100)}.{side}", lambda c, n, z=z: abs(c.z - z) < 0.016
                     and c.x * s_ > 0.02 and abs(c.x - X) < 0.1 and n.y > -0.2, 0.012,
                     cuts=[((0, 0, z + 0.011), (0, 0, 1)), ((0, 0, z - 0.011), (0, 0, -1))])
        ss = Sculpt(st)
        ss.dents(10, (0.004, 0.01), (0.0003, 0.0008), seed=int(z * 100))
        plates.append(st)

    # ---- knee cop (poleyn): a raised dome over the kneecap with a fan crest
    K = Vector((X, -0.07, 0.5))
    k = extract(f"Plate.Knee.{side}", lambda c, n: (c - K).length < 0.078 and n.y < 0.15, 0.019)
    sk = Sculpt(k)
    sk.inflate(nearest_on(k, K + Vector((0, -0.05, 0))), 0.05, 0.012)
    sk.ridge([nearest_on(k, K + Vector((0, -0.1, 0.05))), nearest_on(k, K + Vector((0, -0.1, -0.05)))],
             0.012, 0.003, pinch=0.4, facing=(0, -1, 0))
    for a in (-0.7, 0.7):                                              # the fan's flutes, out to the sides
        sk.crease([nearest_on(k, K + Vector((0.01 * s_ * a, -0.1, 0))),
                   nearest_on(k, K + Vector((0.06 * a, -0.06, 0.0)))], 0.006, 0.0015, facing=(0, -1, 0))
    for a in np.linspace(0, 2 * math.pi, 9)[:-1]:
        rivet(sk, nearest_on(k, K + Vector((0.06 * math.sin(a), -0.06, 0.06 * math.cos(a)))))
    finish_plate(k, seed=21 + s_)
    plates.append(k)

    # ---- sabaton: overlapping lames over the foot, a pointed toe
    f = extract(f"Plate.Sabaton.{side}", lambda c, n: c.z < 0.16 and c.x * s_ > 0.02, 0.006,
                cuts=[((0, 0, 0.142), (0, 0, 1))])
    sf = Sculpt(f)
    sf.grab((X, -0.16, 0.04), 0.06, (0, -0.02, -0.004))               # draw the toe out to a point
    sf.scale_region((X, -0.15, 0.04), 0.05, (0.8, 1.0, 0.85))
    for yy in (0.0, -0.03, -0.06, -0.09, -0.115):
        lame = [nearest_on(f, (X + dx, yy, 0.2)) for dx in np.linspace(-0.05, 0.05, 9)]
        sf.crease(lame, 0.006, 0.002, pinch=0.5, facing=(0, -0.3, 1))
        sf.draw(lame, 0.014, 0.0018, facing=(0, -0.3, 1),
                where=lambda c, yy=yy: np.clip((yy - c[:, 1]) / 0.012, 0, 1) * np.clip((c[:, 1] - yy + 0.03) / 0.01, 0, 1))
    finish_plate(f, seed=31 + s_)
    plates.append(f)

    # ---- spaulder: four lames stepping down over the shoulder
    S = Vector((0.215 * s_, 0.0, 1.43))
    sp = extract(f"Plate.Spaulder.{side}", lambda c, n: (c - S).length < 0.14 and c.z > 1.29
                 and n.dot(Vector((s_, 0, 0.7)).normalized()) > 0.1, 0.02,
                 cuts=[((0, 0, 1.31), (0, 0, -1)), ((0.15 * s_, 0, 0), (-s_, 0, 0)),
                       ((0, -0.095, 0), (0, -1, 0)), ((0, 0.1, 0), (0, 1, 0))])
    ssp = Sculpt(sp)
    ssp.inflate(nearest_on(sp, S + Vector((0.03 * s_, 0, 0.06))), 0.07, 0.008)
    # four lames, each lapping over the one below: a sawtooth step down the shoulder
    L, ZT = 0.03, 1.43
    def saw(c):
        t = np.clip((ZT - c[:, 2]) / L, 0, 3.999)
        f = t - np.floor(t)
        return np.where(c[:, 2] < ZT, f, 0.0)
    out = Vector((s_, 0, 0))
    ssp.co += ssp.nrm * (saw(ssp.co) * 0.0035)[:, None]
    ssp.commit()
    ssp.smooth(iters=1, s=0.3)
    for zk in (ZT - L, ZT - 2 * L, ZT - 3 * L):
        for a in (-0.9, 0.9):
            rivet(ssp, nearest_on(sp, (S.x + 0.12 * s_ * math.cos(a), S.y + 0.12 * math.sin(a), zk + 0.008)))
    finish_plate(sp, seed=41 + s_)
    plates.append(sp)

    # ---- gauntlet cuff: flared over the wrist
    W = WRIST[s_]
    cuff = extract(f"Plate.Cuff.{side}", lambda c, n: 0.92 < c.z < 1.05 and (Vector((c.x, c.y, 0)) -
                   Vector((W.x, W.y, 0))).length < 0.085, 0.012,
                   cuts=[((0, 0, 0.937), (0, 0, -1)), ((0, 0, 1.033), (0, 0, 1))])
    sc = Sculpt(cuff)
    sc.scale_region((W.x, W.y, 0.94), 0.1, (1.14, 1.14, 1.0),
                    where=lambda c: np.clip((1.0 - c[:, 2]) / 0.06, 0, 1))
    sc.ridge([nearest_on(cuff, (W.x + 0.1 * s_, W.y, z)) for z in (0.95, 1.0, 1.03)], 0.01, 0.002, pinch=0.4)
    for a in np.linspace(0, 2 * math.pi, 7)[:-1]:
        rivet(sc, nearest_on(cuff, (W.x + 0.1 * math.cos(a), W.y + 0.1 * math.sin(a), 1.02)), r=0.0036)
    finish_plate(cuff, seed=51 + s_)
    plates.append(cuff)


# back onto him, nothing sunk into his mail
warp.to_new(plates)
body.data = body_real
print("FIT moved", warp.fit_out(plates, body, 0.0025))
for o in list(scene.objects):
    if o.name in ("Man", "Eye.L", "Eye.R"):
        bpy.data.objects.remove(o)
bpy.data.objects.remove(body)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
for p in plates:
    print("ARMOUR", p.name, len(p.data.vertices))
