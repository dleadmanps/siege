# Shared Blender helpers for the model scripts: textured materials, a bmesh Builder with
# triplanar UVs, transforms, Nordic building parts, export and fracturing.
# Imported by build_buildings.py, build_trebuchet.py and build_camp.py.
import math
import random
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "assets/textures/wood"
OUT = ROOT / "assets/models/buildings"
OUT.mkdir(parents=True, exist_ok=True)


def tinted_image(path, tint):
    """Load an albedo image with `tint` multiplied in (glTF drops Mix nodes, so bake it)."""
    import numpy as np
    key = f"{Path(path).stem}_{'_'.join(f'{c:.2f}' for c in tint)}"
    if key in bpy.data.images:
        return bpy.data.images[key]
    src = bpy.data.images.load(str(path))
    px = np.empty(len(src.pixels), dtype=np.float32)
    src.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    px[:, :3] = np.clip(px[:, :3] * np.array(tint, dtype=np.float32), 0.0, 1.0)
    img = bpy.data.images.new(key, src.size[0], src.size[1], alpha=False)
    img.pixels.foreach_set(px.ravel())
    img.file_format = "PNG"
    img.filepath_raw = str(Path(bpy.app.tempdir) / f"{key}.png")
    img.save()
    return img

# ---------------------------------------------------------------- materials

_mats = {}


def mat(key):
    if key in _mats:
        return _mats[key]
    spec = {
        "thatch": ("thatch_roof_angled", (1.6, 1.22, 0.55)),
        "stone": ("rustic_stone_wall", (0.9, 0.92, 0.9)),
        "planks": ("weathered_planks", (0.58, 0.55, 0.52)),
        "logs": ("pine_bark", (0.7, 0.6, 0.55)),
        "trim": ("weathered_planks", (0.38, 0.33, 0.3)),
        "dark": (None, (0.035, 0.03, 0.028)),
        "beam": ("weathered_planks", (0.62, 0.56, 0.5)),
        "iron": (None, (0.06, 0.06, 0.065)),
        "steel": (None, (0.55, 0.56, 0.58)),
        "mail": (None, (0.32, 0.33, 0.35)),
        "canvas": (None, (0.78, 0.75, 0.68)),
        "canvas_dark": (None, (0.06, 0.06, 0.07)),
        "cloth_red": (None, (0.42, 0.08, 0.05)),
        "cloth_brown": (None, (0.28, 0.17, 0.09)),
        "cloth_cream": (None, (0.7, 0.66, 0.56)),
        "leather": (None, (0.22, 0.12, 0.06)),
        "skin": (None, (0.62, 0.42, 0.32)),
        "yellow": (None, (0.75, 0.55, 0.08)),
    }[key]
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = 0.92
    if spec[0] is None:
        b.inputs["Base Color"].default_value = (*spec[1], 1)
        if key in ("iron", "steel", "mail"):
            b.inputs["Metallic"].default_value = 0.85
            b.inputs["Roughness"].default_value = 0.45 if key == "steel" else 0.6
    else:
        def tex(suffix, cs):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(str(TEX / f"{spec[0]}_{suffix}.png"))
            t.image.colorspace_settings.name = cs
            return t
        alb = nt.nodes.new("ShaderNodeTexImage")
        alb.image = tinted_image(TEX / f"{spec[0]}_albedo.png", spec[1])
        nt.links.new(alb.outputs["Color"], b.inputs["Base Color"])
        r = tex("rough", "Non-Color")
        nt.links.new(r.outputs["Color"], b.inputs["Roughness"])
        n = tex("normal", "Non-Color")
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    _mats[key] = m
    return m


UV_SCALE = {"thatch": 3.0, "stone": 2.0, "planks": 3.2, "logs": 1.2, "trim": 2.0, "dark": 2.0, "beam": 2.4}
UV_SCALE = dict(UV_SCALE, **{k: 2.0 for k in ("iron", "steel", "mail", "canvas", "canvas_dark", "cloth_red",
                                              "cloth_brown", "cloth_cream", "leather", "skin", "yellow")})

# ---------------------------------------------------------------- mesh building
# Everything for one building goes into one bmesh; each face remembers its material.


class Builder:
    def __init__(self, base=Matrix.Identity(4)):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.keys = []
        self.base = base

    def _finish(self, verts, faces, key, matrix):
        m = self.base @ matrix
        for v in verts:
            v.co = m @ v.co
        if key not in self.keys:
            self.keys.append(key)
        idx = self.keys.index(key)
        s = UV_SCALE[key]
        for f in faces:
            f.material_index = idx
            f.normal_update()
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for loop in f.loops:
                c = loop.vert.co
                if ax == 0:
                    uv = (c.y, c.z)
                elif ax == 1:
                    uv = (c.x, c.z)
                else:
                    uv = (c.x, c.y)
                loop[self.uv].uv = (uv[0] / s, uv[1] / s)

    def box(self, size, matrix, key):
        r = bmesh.ops.create_cube(self.bm, size=1.0)
        verts = r["verts"]
        for v in verts:
            v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
        faces = list({f for v in verts for f in v.link_faces})
        self._finish(verts, faces, key, matrix)

    def cyl(self, radius, depth, matrix, key, segs=10, radius2=None):
        r = bmesh.ops.create_cone(self.bm, cap_ends=True, segments=segs, radius1=radius,
                                  radius2=radius if radius2 is None else radius2, depth=depth)
        verts = r["verts"]
        faces = list({f for v in verts for f in v.link_faces})
        self._finish(verts, faces, key, matrix)

    def prism(self, pts, thickness, matrix, key):
        """Extrude a polygon in the XZ plane along Y by `thickness` (centred)."""
        a = [self.bm.verts.new((x, -thickness / 2, z)) for x, z in pts]
        b = [self.bm.verts.new((x, thickness / 2, z)) for x, z in pts]
        faces = [self.bm.faces.new(a[::-1]), self.bm.faces.new(b)]
        n = len(pts)
        for i in range(n):
            j = (i + 1) % n
            faces.append(self.bm.faces.new((a[i], a[j], b[j], b[i])))
        self._finish(a + b, faces, key, matrix)

    def to_object(self, name):
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for k in self.keys:
            me.materials.append(mat(k))
        ob = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(ob)
        return ob


def T(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def RX(a):
    return Matrix.Rotation(a, 4, "X")


def RY(a):
    return Matrix.Rotation(a, 4, "Y")


def RZ(a):
    return Matrix.Rotation(a, 4, "Z")


# ---------------------------------------------------------------- parts


def gable_roof(b, W, L, wall_top, pitch_deg, overhang=0.9, thick=0.5, horns=True):
    """Thick thatch over a W (x) by L (y) body, ridge along Y."""
    a = math.radians(pitch_deg)
    half = W / 2 + overhang
    ridge = wall_top + (W / 2) * math.tan(a) + 0.25
    slope = half / math.cos(a)
    Ly = L + 2 * overhang * 0.8
    for side in (1, -1):
        cx = side * half / 2
        cz = ridge - (half / 2) * math.tan(a)
        m = T(cx, 0, cz) @ RY(a * side) @ T(0, 0, thick / 2 - 0.1)
        b.box((slope + 0.25, Ly, thick), m, "thatch")
        # rounded, rolled eave
        ex = side * (half - 0.05)
        ez = ridge - half * math.tan(a) + 0.05
        b.cyl(thick * 0.62, Ly, T(ex, 0, ez) @ RX(math.pi / 2), "thatch", segs=10)
    # ridge roll
    b.cyl(0.36, Ly + 0.1, T(0, 0, ridge + 0.32) @ RX(math.pi / 2), "thatch", segs=10)
    # gable walls (planks) and crossed gable boards
    for end in (1, -1):
        y = end * (L / 2)
        b.prism([(-W / 2, wall_top), (W / 2, wall_top), (0, wall_top + (W / 2) * math.tan(a))], 0.16, T(0, y, 0), "planks")
        if horns:
            for side in (1, -1):
                length = slope + 1.1
                m = T(0, end * (Ly / 2 + 0.02), ridge + 0.55) @ RY(a * side) @ T(side * (length / 2 - 0.9), 0, 0)
                b.box((length, 0.1, 0.32), m, "trim")
    return ridge


def body(b, W, L, floor, wall_h, windows=True, door=True, door_w=1.2, plank_key="planks"):
    top = floor + wall_h
    t = 0.2
    # walls
    for side in (1, -1):
        b.box((t, L, wall_h), T(side * (W / 2 - t / 2), 0, floor + wall_h / 2), plank_key)
        b.box((W, t, wall_h), T(0, side * (L / 2 - t / 2), floor + wall_h / 2), plank_key)
    # floor slab
    b.box((W, L, 0.2), T(0, 0, floor - 0.1), "trim")
    # log posts: corners and every ~3 m on the long walls
    for sx in (1, -1):
        for sy in (1, -1):
            b.cyl(0.2, wall_h + 0.2, T(sx * W / 2, sy * L / 2, floor + wall_h / 2), "logs")
        n = max(1, int(L / 3.2))
        for k in range(1, n):
            y = -L / 2 + L * k / n
            b.cyl(0.16, wall_h, T(sx * (W / 2 + 0.02), y, floor + wall_h / 2), "logs")
    # top plate and sill beams
    for side in (1, -1):
        b.box((0.3, L + 0.5, 0.28), T(side * W / 2, 0, top - 0.1), "logs")
        b.box((0.3, L + 0.3, 0.25), T(side * W / 2, 0, floor + 0.1), "logs")
        b.box((W + 0.5, 0.3, 0.28), T(0, side * L / 2, top - 0.1), "logs")
    if door:
        # front door (-Y) with a heavy frame
        b.box((door_w, 0.12, 2.1), T(0, -L / 2 - 0.02, floor + 1.05), "trim")
        b.box((door_w + 0.4, 0.2, 0.22), T(0, -L / 2 - 0.08, floor + 2.2), "logs")
        for s in (1, -1):
            b.box((0.18, 0.2, 2.2), T(s * (door_w / 2 + 0.1), -L / 2 - 0.08, floor + 1.1), "logs")
    if windows:
        n = max(1, int(L / 3.2))
        for side in (1, -1):
            for k in range(n):
                y = -L / 2 + L * (k + 0.5) / n
                b.box((0.08, 0.7, 0.55), T(side * (W / 2 + 0.01), y, floor + 1.55), "dark")
                b.box((0.12, 0.9, 0.12), T(side * (W / 2 + 0.05), y, floor + 1.88), "trim")
                b.box((0.12, 0.9, 0.12), T(side * (W / 2 + 0.05), y, floor + 1.22), "trim")
    return top


def plinth(b, W, L, floor, depth=1.2):
    b.box((W + 0.5, L + 0.5, floor + depth), T(0, 0, (floor - depth) / 2), "stone")


def porch(b, W, L, floor, wall_top, depth=2.3):
    """Front porch along -Y: deck, posts, a thatched lean-to and steps."""
    y0 = -L / 2 - depth / 2
    b.box((W + 0.6, depth, 0.18), T(0, y0, floor - 0.09), "trim")
    for sx in (-1, 0, 1):
        x = sx * (W / 2)
        b.cyl(0.15, wall_top - floor - 0.3, T(x, -L / 2 - depth + 0.2, floor + (wall_top - floor - 0.3) / 2), "logs")
    b.box((W + 0.8, 0.22, 0.24), T(0, -L / 2 - depth + 0.2, wall_top - 0.35), "logs")
    a = math.atan2(0.9, depth + 0.6)
    m = T(0, -L / 2 - (depth + 0.6) / 2, wall_top - 0.1) @ RX(-a) @ T(0, 0, 0.18)
    b.box((W + 1.2, depth + 1.0, 0.35), m, "thatch")
    b.cyl(0.22, W + 1.2, T(0, -L / 2 - depth - 0.75, wall_top - 0.95) @ RY(math.pi / 2), "thatch", segs=8)
    # steps down to the ground
    steps = max(1, int(round(floor / 0.25)))
    for s in range(steps):
        z = floor - (s + 1) * floor / steps
        b.box((1.8, 0.38, floor / steps), T(0, -L / 2 - depth - 0.19 - s * 0.36, z + floor / steps / 2), "trim")


def chimney(b, x, y, z0, z1):
    b.box((0.8, 0.8, z1 - z0), T(x, y, (z0 + z1) / 2), "stone")


def house(b, W, L, wall_h=3.2, pitch=48, floor=0.7, porch_on=True, chim=True, windows=True, horns=True):
    plinth(b, W, L, floor)
    top = body(b, W, L, floor, wall_h, windows=windows)
    ridge = gable_roof(b, W, L, top, pitch, horns=horns)
    if porch_on:
        porch(b, W, L, floor, top)
    if chim:
        chimney(b, W * 0.22, L * 0.2, top - 1, ridge + 0.9)
    return top, ridge


def export(ob, name, out=None):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.shade_flat()
    path = (out or OUT) / f"{name}.glb"
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True)
    print("EXPORTED", name, tuple(round(v, 1) for v in ob.dimensions), len(ob.data.polygons))


def fresh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()




# ---------------------------------------------------------------- fracturing


def _split(bm, axis, coord):
    """Cut a bmesh in two at `coord` along `axis`, capping the cut. Returns (below, above)."""
    no = Vector((0, 0, 0))
    no[axis] = 1.0
    co = Vector((0, 0, 0))
    co[axis] = coord
    out = []
    for keep_below in (True, False):
        part = bm.copy()
        r = bmesh.ops.bisect_plane(part, geom=part.verts[:] + part.edges[:] + part.faces[:], dist=1e-5,
                                   plane_co=co, plane_no=no, clear_outer=keep_below, clear_inner=not keep_below)
        edges = [e for e in r["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if edges:
            try:
                bmesh.ops.holes_fill(part, edges=edges, sides=0)
            except Exception:  # noqa: BLE001 - an open cut is only cosmetic
                pass
        out.append(part if part.faces else None)
        if not part.faces:
            part.free()
    return out


def fracture(ob, cell=(1.7, 1.7, 1.5), cap_key="trim"):
    """Cut a building into grid chunks, each its own object with its origin at its centre."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    lo = Vector((min(v.co[i] for v in bm.verts) for i in range(3)))
    hi = Vector((max(v.co[i] for v in bm.verts) for i in range(3)))
    pieces = [bm]
    for axis in range(3):
        n = max(1, round((hi[axis] - lo[axis]) / cell[axis]))
        step = (hi[axis] - lo[axis]) / n
        for k in range(1, n):
            c = lo[axis] + step * k
            nxt = []
            for p in pieces:
                if min(v.co[axis] for v in p.verts) >= c or max(v.co[axis] for v in p.verts) <= c:
                    nxt.append(p)
                    continue
                for q in _split(p, axis, c):
                    if q is not None:
                        nxt.append(q)
                p.free()
            pieces = nxt

    mats = list(ob.data.materials)
    names = [m.name for m in mats]
    cap = names.index(cap_key) if cap_key in names else 0
    chunks = []
    for i, p in enumerate(pieces):
        if len(p.verts) < 4:
            p.free()
            continue
        uv = p.loops.layers.uv.active
        for f in p.faces:
            # Cap faces come out with no UVs; give them the trim wood, projected like the rest.
            if uv and all(l[uv].uv.length_squared == 0.0 for l in f.loops):
                f.material_index = cap
                f.normal_update()
                ax = max(range(3), key=lambda a: abs(f.normal[a]))
                for l in f.loops:
                    c = l.vert.co
                    u, v = ((c.y, c.z), (c.x, c.z), (c.x, c.y))[ax]
                    l[uv].uv = (u / 2.0, v / 2.0)
        centre = sum((v.co for v in p.verts), Vector()) / len(p.verts)
        bmesh.ops.translate(p, verts=p.verts, vec=-centre)
        me = bpy.data.meshes.new(f"chunk_{i}")
        p.to_mesh(me)
        p.free()
        for m in mats:
            me.materials.append(m)
        chunk = bpy.data.objects.new(f"chunk_{i:03d}", me)
        chunk.location = centre
        bpy.context.collection.objects.link(chunk)
        chunks.append(chunk)
    return chunks


def export_fractured(ob, name, cell=(1.7, 1.7, 1.5)):
    """Export `ob` cut into chunks to OUT/fractured/<name>.glb (one node per chunk)."""
    out = OUT / "fractured"
    out.mkdir(parents=True, exist_ok=True)
    chunks = fracture(ob, cell)
    bpy.ops.object.select_all(action="DESELECT")
    for c in chunks:
        c.select_set(True)
    bpy.context.view_layer.objects.active = chunks[0]
    bpy.ops.object.shade_flat()
    bpy.ops.export_scene.gltf(filepath=str(out / f"{name}.glb"), export_format="GLB", use_selection=True,
                              export_apply=True)
    print("FRACTURED", name, len(chunks), "chunks")
