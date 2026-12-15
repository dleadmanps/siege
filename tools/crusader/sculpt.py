"""A small sculpting engine for background Blender: the brushes of Sculpt Mode, as stroke maths.

Blender's viewport brushes need a window, so headless builds sculpt with these instead. Each
brush works like its Sculpt Mode namesake on a dense mesh (voxel-remeshed or subdivided):
a stroke is a polyline with a radius, and every vertex within the radius moves by the brush's
rule, weighted by a smooth falloff of its distance from the stroke. Front-facing masks keep a
stroke on one side of thin forms, as the viewport does.

    s = Sculpt(obj)
    s.draw([p0, p1, p2], r=0.03, h=0.004)            # raise a ridge along the stroke
    s.crease([...], r=0.012, depth=0.003)           # cut a sharp valley (fold, seam)
    s.flatten(center, r, normal, s=1.0)             # plane / scrape a flat facet
    s.inflate(center, r, h)                          # swell a mass
    s.grab(center, r, delta)                         # move a mass
    s.smooth(center=None, r=None, iters=2)           # relax (everything, or a local area)
    s.commit()                                       # write back to the mesh
"""
import math
import random

import bpy
import numpy as np
from mathutils import Vector


def _v(p):
    return np.asarray(tuple(p), dtype=np.float64)


class Sculpt:
    def __init__(self, obj):
        self.obj = obj
        me = obj.data
        n = len(me.vertices)
        self.co = np.empty(n * 3)
        me.vertices.foreach_get("co", self.co)
        self.co = self.co.reshape(n, 3)
        e = np.empty(len(me.edges) * 2, dtype=np.int64)
        me.edges.foreach_get("vertices", e)
        self.edges = e.reshape(-1, 2)
        self.deg = np.bincount(self.edges.ravel(), minlength=n).astype(np.float64)
        self.deg[self.deg == 0] = 1.0
        self._normals()

    # ------------------------------------------------------------ bookkeeping
    def _normals(self):
        me = self.obj.data
        me.vertices.foreach_set("co", self.co.ravel())
        me.update()
        nr = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("normal", nr)
        self.nrm = nr.reshape(-1, 3)

    def commit(self):
        self._normals()

    @staticmethod
    def falloff(d, r):
        t = np.clip(d / r, 0.0, 1.0)
        return (1.0 - t * t) ** 2            # Blender's "smooth" curve

    def _stroke_dist(self, pts):
        """Distance of every vertex from a polyline, and the closest point on it."""
        pts = [_v(p) for p in pts]
        if len(pts) == 1:
            d = np.linalg.norm(self.co - pts[0], axis=1)
            return d, np.broadcast_to(pts[0], self.co.shape).copy()
        best = np.full(len(self.co), np.inf)
        close = np.zeros_like(self.co)
        for a, b in zip(pts[:-1], pts[1:]):
            ab = b - a
            t = np.clip(((self.co - a) @ ab) / max(ab @ ab, 1e-12), 0.0, 1.0)
            c = a + t[:, None] * ab
            d = np.linalg.norm(self.co - c, axis=1)
            m = d < best
            best[m] = d[m]
            close[m] = c[m]
        return best, close

    def _mask(self, f, facing=None, where=None):
        if facing is not None:
            fd = _v(facing)
            fd = fd / np.linalg.norm(fd)
            f = f * np.clip((self.nrm @ fd) * 2.5, 0.0, 1.0)
        if where is not None:
            f = f * where(self.co)
        return f

    # ------------------------------------------------------------ brushes
    def draw(self, pts, r, h, direction=None, facing=None, where=None):
        """Draw / Clay: push the surface out (h > 0) or in along its normal (or `direction`)."""
        d, _ = self._stroke_dist(pts)
        f = self._mask(self.falloff(d, r), facing, where)
        dirs = self.nrm if direction is None else np.broadcast_to(_v(direction) / np.linalg.norm(_v(direction)), self.co.shape)
        self.co += dirs * (h * f)[:, None]
        self.commit()

    def inflate(self, center, r, h, facing=None, where=None):
        self.draw([center], r, h, facing=facing, where=where)

    def crease(self, pts, r, depth, pinch=0.6, facing=None, where=None):
        """Crease: a sharp valley. Pinches the surface toward the stroke and pushes it in."""
        d, c = self._stroke_dist(pts)
        f = self._mask(self.falloff(d, r), facing, where)
        sharp = self._mask(self.falloff(d, r * 0.45), facing, where)
        to = c - self.co
        to -= self.nrm * np.einsum("ij,ij->i", to, self.nrm)[:, None]       # tangential part only
        self.co += to * (pinch * f)[:, None]
        self.co -= self.nrm * (depth * sharp)[:, None]
        self.commit()

    def ridge(self, pts, r, h, pinch=0.5, facing=None, where=None):
        """Draw Sharp / Pinch out: a crisp raised edge (plate flutes, seams, rims)."""
        d, c = self._stroke_dist(pts)
        f = self._mask(self.falloff(d, r), facing, where)
        sharp = self._mask(self.falloff(d, r * 0.45), facing, where)
        to = c - self.co
        to -= self.nrm * np.einsum("ij,ij->i", to, self.nrm)[:, None]
        self.co += to * (pinch * f)[:, None]
        self.co += self.nrm * (h * sharp)[:, None]
        self.commit()

    def flatten(self, center, r, normal, s=1.0, offset=0.0, mode="both", where=None, shape="sphere"):
        """Flatten / Scrape / Fill toward the plane through center (+offset along normal)."""
        c = _v(center)
        n = _v(normal)
        n = n / np.linalg.norm(n)
        if shape == "slab":           # a plane brush with no radial falloff inside r (big facets)
            d = np.linalg.norm((self.co - c) - np.outer((self.co - c) @ n, n), axis=1)
            f = np.clip((r - d) / (0.25 * r), 0.0, 1.0)
        else:
            f = self.falloff(np.linalg.norm(self.co - c, axis=1), r)
        f = self._mask(f, None, where)
        h = (self.co - c) @ n - offset
        if mode == "scrape":
            h = np.maximum(h, 0.0)
        elif mode == "fill":
            h = np.minimum(h, 0.0)
        self.co -= np.outer(h * f * s, n)
        self.commit()

    def grab(self, center, r, delta, where=None):
        f = self._mask(self.falloff(np.linalg.norm(self.co - _v(center), axis=1), r), None, where)
        self.co += np.outer(f, _v(delta))
        self.commit()

    def scale_region(self, center, r, factors, where=None):
        """Elastic deform, scale mode: widen / narrow a mass about its centre."""
        c = _v(center)
        f = self._mask(self.falloff(np.linalg.norm(self.co - c, axis=1), r), None, where)
        self.co += (self.co - c) * (_v(factors) - 1.0) * f[:, None]
        self.commit()

    def smooth(self, center=None, r=None, iters=2, s=0.5, where=None):
        if center is None:
            f = np.ones(len(self.co))
        else:
            f = self.falloff(np.linalg.norm(self.co - _v(center), axis=1), r)
        if where is not None:
            f = f * where(self.co)
        a, b = self.edges[:, 0], self.edges[:, 1]
        for _ in range(iters):
            acc = np.zeros_like(self.co)
            np.add.at(acc, a, self.co[b])
            np.add.at(acc, b, self.co[a])
            avg = acc / self.deg[:, None]
            self.co += (avg - self.co) * (s * f)[:, None]
        self.commit()

    def dents(self, count, r_range, depth_range, where=None, seed=1, facing_out=True):
        """Hammer marks and dings: many small Draw dabs, inward, at random surface points."""
        rng = random.Random(seed)
        idx = np.arange(len(self.co))
        if where is not None:
            idx = idx[where(self.co) > 0.5]
        if len(idx) == 0:
            return
        for _ in range(count):
            i = idx[rng.randrange(len(idx))]
            r = rng.uniform(*r_range)
            d = np.linalg.norm(self.co - self.co[i], axis=1)
            m = d < r
            f = self.falloff(d[m], r) * (np.clip(self.nrm[m] @ self.nrm[i], 0, 1))
            self.co[m] -= self.nrm[i] * rng.uniform(*depth_range) * f[:, None]
        self.commit()


# ---------------------------------------------------------------- base-mesh helpers

def skin_base(name, nodes, edges, voxel, smooth_iters=4):
    """A ZSphere-style base: a skin-modifier armature of nodes [(pos, (rx, ry))] and edges,
    fused into one closed volume by voxel remeshing, ready to sculpt."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p, _ in nodes], edges, [])
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.modifiers.new("skin", "SKIN")
    for sv, (_, rad) in zip(me.skin_vertices[0].data, nodes):
        sv.radius = rad
    me.skin_vertices[0].data[0].use_root = True
    sub = ob.modifiers.new("sub", "SUBSURF")
    sub.levels = 2
    apply_all(ob)
    remesh(ob, voxel)
    s = Sculpt(ob)
    s.smooth(iters=smooth_iters, s=0.5)
    return ob


def apply_all(ob):
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.view_layer.objects:
        o.select_set(o == ob)
    for m in list(ob.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)


def remesh(ob, voxel):
    ob.data.remesh_voxel_size = voxel
    ob.data.remesh_voxel_adaptivity = 0.0
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.view_layer.objects:
        o.select_set(o == ob)
    bpy.ops.object.voxel_remesh()


def join_remesh(name, obs, voxel):
    """Fuse several sculpt volumes into one (DynaMesh)."""
    for o in bpy.context.view_layer.objects:
        o.select_set(o in obs)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    ob = obs[0]
    ob.name = name
    remesh(ob, voxel)
    return ob


def boolean(ob, cutter, op="DIFFERENCE"):
    m = ob.modifiers.new("bool", "BOOLEAN")
    m.object = cutter
    m.operation = op
    m.solver = "EXACT"
    m.use_hole_tolerant = True
    apply_all(ob)
    bpy.data.objects.remove(cutter)
