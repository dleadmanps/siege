# Builds a realistic Norway spruce for the game, after references/spruce-tree (#1: conical crown,
# tiered branches that droop then curl up at the tips, curtains of hanging shoots, sunlit
# yellow-green outside over a dark interior) and references/pine-tree (massed forest).
#
#   1. Needle atlas: real needle sprays (thousands of tiny needles on twigs) rendered top-down in
#      Cycles into a 2x2 atlas: albedo (with alpha and needle-scale AO) and a tangent normal map.
#      Tiles 0/2: flat sprays that lie along a branch. Tiles 1/3: hanging comb sprays.
#   2. Tree: tapered trunk, whorls of branches plus smaller inter-whorl branches, needle cards
#      along each branch (sprays fanning to both sides, curtains hanging below). One skeleton for
#      every LOD, so the silhouette holds when they switch.
#      Foliage normals point out of the crown so it shades as one mass; vertex colour R = crown AO,
#      G = per-card variation, B = 1 on foliage (wind flutter).
#   3. LOD0..LOD2 from the same skeleton with fewer, bigger cards; LOD3 is three crossed quads
#      with the tree itself rendered onto them (impostor).
#
# Run: blender --background --factory-startup --python tools/build_spruce.py
# Or the whole chain: tools/rebuild_spruce.sh
import math, random
from pathlib import Path
import bpy, bmesh
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "assets/textures/spruce"
TEX.mkdir(parents=True, exist_ok=True)
RAW = ROOT / "tools/_spruce_raw"          # raw renders; finish_spruce_textures.py writes the game copies
RAW.mkdir(parents=True, exist_ok=True)
(RAW / ".gdignore").touch()
GLB = ROOT / "assets/models/spruce_real.glb"
BARK_IMG = ROOT / "assets/textures/wood/pine_bark_albedo.png"

SEED = 11
H = 15.0               # tree height (m); instances are scaled 0.65..1.35 on the terrain
CROWN_BASE = 1.4       # lowest living whorl
ATLAS = 2048
IMP_W, IMP_H = 1024, 2048
UP = Vector((0, 0, 1))

# Linear colours.
NEEDLE_DARK = (0.016, 0.042, 0.018)
NEEDLE_MID = (0.03, 0.068, 0.024)
NEEDLE_YOUNG = (0.085, 0.15, 0.032)
TWIG = (0.09, 0.055, 0.03)


# ---------------------------------------------------------------- scene helpers

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.cycles.use_denoising = False
    sc.cycles.transparent_max_bounces = 128
    sc.cycles.max_bounces = 0
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.render.filter_size = 1.0
    view("Standard")
    return sc


def view(name):
    vs = bpy.context.scene.view_settings
    try:
        vs.view_transform = name
    except TypeError as e:
        print("VIEW", name, "unavailable:", e)
    vs.look = "None"
    vs.exposure = 0.0
    vs.gamma = 1.0


def ortho_camera(loc, rot, scale, res):
    cam = bpy.data.cameras.new("Cam")
    cam.type = "ORTHO"
    cam.ortho_scale = scale
    cam.clip_start = 0.01
    cam.clip_end = 500
    ob = bpy.data.objects.new("Cam", cam)
    bpy.context.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    sc = bpy.context.scene
    sc.camera = ob
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    return ob


def node_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def emission_attr_material(name):
    """Needle albedo for the atlas: vertex colour x (0.45 + 0.55 AO)."""
    m, nt, out = node_mat(name)
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Col"
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = 0.02
    ao.only_local = True
    remap = nt.nodes.new("ShaderNodeMath")
    remap.operation = "MULTIPLY_ADD"
    remap.inputs[1].default_value = 0.55
    remap.inputs[2].default_value = 0.45
    nt.links.new(ao.outputs["AO"], remap.inputs[0])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(attr.outputs["Color"], mul.inputs[6])
    nt.links.new(remap.outputs[0], mul.inputs[7])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def normal_material(name):
    """Camera-space normal as colour: a tangent-space normal map for a card facing the camera."""
    m, nt, out = node_mat(name)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    vt = nt.nodes.new("ShaderNodeVectorTransform")
    vt.vector_type = "NORMAL"
    vt.convert_from = "WORLD"
    vt.convert_to = "CAMERA"
    nt.links.new(geo.outputs["Normal"], vt.inputs[0])
    # Blender's camera space looks down -Z; flip Z so a normal facing the camera is +Z.
    flip = nt.nodes.new("ShaderNodeVectorMath")
    flip.operation = "MULTIPLY"
    flip.inputs[1].default_value = (1.0, 1.0, -1.0)
    nt.links.new(vt.outputs[0], flip.inputs[0])
    ma = nt.nodes.new("ShaderNodeVectorMath")
    ma.operation = "MULTIPLY_ADD"
    ma.inputs[1].default_value = (0.5, 0.5, 0.5)
    ma.inputs[2].default_value = (0.5, 0.5, 0.5)
    nt.links.new(flip.outputs[0], ma.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(ma.outputs[0], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def textured_emission_material(name, image_path, use_alpha):
    """For the impostor render: texture x vertex AO, cut out by the texture's alpha."""
    m, nt, out = node_mat(name)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(image_path), check_existing=True)
    tex.interpolation = "Closest" if use_alpha else "Linear"
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    nt.links.new(uv.outputs[0], tex.inputs[0])
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Col"
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(attr.outputs["Color"], sep.inputs[0])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mul.inputs[6])
    nt.links.new(sep.outputs[0], mul.inputs[7])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mul.outputs[2], em.inputs["Color"])
    if use_alpha:
        cut = nt.nodes.new("ShaderNodeMath")
        cut.operation = "GREATER_THAN"
        cut.inputs[1].default_value = 0.45
        nt.links.new(tex.outputs["Alpha"], cut.inputs[0])
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(cut.outputs[0], mix.inputs[0])
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def render(path):
    sc = bpy.context.scene
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print("RENDERED", Path(path).name)


def frame(t):
    """Orthonormal frame around tangent t: (t, a, b)."""
    t = t.normalized()
    ref = UP if abs(t.dot(UP)) < 0.95 else Vector((1, 0, 0))
    a = t.cross(ref).normalized()
    b = t.cross(a).normalized()
    return t, a, b


# ---------------------------------------------------------------- 1. needle atlas

def polyline(pts):
    lens = [0.0]
    for i in range(1, len(pts)):
        lens.append(lens[-1] + (pts[i] - pts[i - 1]).length)
    return lens


def at(pts, lens, d):
    for i in range(1, len(pts)):
        if lens[i] >= d or i == len(pts) - 1:
            seg = max(lens[i] - lens[i - 1], 1e-9)
            k = min(max((d - lens[i - 1]) / seg, 0.0), 1.0)
            return pts[i - 1].lerp(pts[i], k), (pts[i] - pts[i - 1]).normalized()
    return pts[-1], (pts[-1] - pts[-2]).normalized()


def curve(p0, direction, length, bend, n, rng, wiggle=0.02):
    """A gently curving shoot in the XY plane."""
    pts = [p0.copy()]
    ang = math.atan2(direction.y, direction.x)
    p = p0.copy()
    for i in range(n):
        ang += bend / n + rng.uniform(-wiggle, wiggle)
        p = p + Vector((math.cos(ang), math.sin(ang), 0)) * (length / n)
        pts.append(p.copy())
    return pts


class Spray:
    def __init__(self):
        self.bm = bmesh.new()
        self.col = self.bm.verts.layers.float_color.new("Col")

    def twig(self, pts, r0, r1):
        lens = polyline(pts)
        rings = []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            _, a, b = frame(t)
            r = r0 + (r1 - r0) * lens[i] / max(lens[-1], 1e-9)
            ring = []
            for k in range(4):
                ang = k * math.tau / 4
                v = self.bm.verts.new(p + (a * math.cos(ang) + b * math.sin(ang)) * r)
                v[self.col] = (*TWIG, 1)
                ring.append(v)
            rings.append(ring)
        for i in range(len(rings) - 1):
            for k in range(4):
                self.bm.faces.new((rings[i][k], rings[i][(k + 1) % 4], rings[i + 1][(k + 1) % 4], rings[i + 1][k]))

    def needles(self, pts, rng, step=0.0019, length=0.038, width=0.0026, young=0.3):
        lens = polyline(pts)
        total = lens[-1]
        d = 0.004
        while d < total:
            p, t = at(pts, lens, d)
            s = d / total
            _, side, up = frame(t)
            phi = rng.uniform(0, math.tau)
            theta = rng.uniform(0.75, 1.3) * (1.0 - 0.35 * s ** 3)   # tighter at the shoot tip
            dirn = (t * math.cos(theta) + (side * math.cos(phi) + up * math.sin(phi)) * math.sin(theta)).normalized()
            ln = length * rng.uniform(0.8, 1.15) * (1.0 - 0.45 * s ** 4)
            if s > 1.0 - young:
                base = NEEDLE_YOUNG
                mix = rng.uniform(0.0, 0.35)
                c = tuple(base[i] * (1 - mix) + NEEDLE_MID[i] * mix for i in range(3))
            else:
                c = NEEDLE_DARK if rng.random() < 0.55 else NEEDLE_MID
            j = rng.uniform(0.82, 1.18)
            c = tuple(x * j for x in c)
            _, a, b = frame(dirn)
            w = width * rng.uniform(0.85, 1.15)
            base_vs = []
            for k in range(4):
                ang = k * math.tau / 4 + 0.785
                v = self.bm.verts.new(p + (a * math.cos(ang) + b * math.sin(ang)) * w)
                v[self.col] = (*c, 1)
                base_vs.append(v)
            tip = self.bm.verts.new(p + dirn * ln)
            tip[self.col] = (*(min(x * 1.35, 1) for x in c), 1)
            for k in range(4):
                self.bm.faces.new((base_vs[k], base_vs[(k + 1) % 4], tip))
            d += step * rng.uniform(0.7, 1.3)

    def shoot(self, pts, rng, r0, r1, **kw):
        self.twig(pts, r0, r1)
        self.needles(pts, rng, **kw)

    def finish(self, name, mat):
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for poly in me.polygons:
            poly.use_smooth = True
        me.color_attributes.active_color = me.color_attributes["Col"]
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(ob)
        return ob


def flat_spray(sp, o, rng):
    """A spray seen from above: main shoot left to right, side shoots fanning forward."""
    main = curve(o + Vector((0.03, 0.5, 0)), Vector((1, rng.uniform(-0.05, 0.05), 0)), 0.93, rng.uniform(-0.12, 0.12), 14, rng)
    sp.shoot(main, rng, 0.0045, 0.0016, young=0.22)
    lens = polyline(main)
    x, side = 0.08, 1
    while x < 0.88:
        p, t = at(main, lens, x * lens[-1])
        ang = math.atan2(t.y, t.x) + side * rng.uniform(0.75, 1.0)
        ln = (0.42 * (1 - x) ** 0.5 + 0.07) * rng.uniform(0.85, 1.1)
        dirn = Vector((math.cos(ang), math.sin(ang), 0))
        # Keep the shoot inside the tile.
        room = ((o.y + 0.96 - p.y) / max(dirn.y, 1e-3)) if dirn.y > 0 else ((p.y - o.y - 0.04) / max(-dirn.y, 1e-3))
        ln = min(ln, room * 0.92)
        sh = curve(p, dirn, ln, -side * rng.uniform(0.15, 0.4), 8, rng)
        sp.shoot(sh, rng, 0.0028, 0.0012)
        if ln > 0.12:
            sl = polyline(sh)
            for k, f in enumerate((0.3, 0.5, 0.7)):
                q, tq = at(sh, sl, f * sl[-1])
                s2 = 1 if k % 2 == 0 else -1
                a2 = math.atan2(tq.y, tq.x) + s2 * 0.8
                l2 = rng.uniform(0.07, 0.12)
                sub = curve(q, Vector((math.cos(a2), math.sin(a2), 0)), l2, 0.0, 4, rng)
                if all(o.y + 0.03 < v.y < o.y + 0.97 and v.x < o.x + 0.98 for v in sub):
                    sp.shoot(sub, rng, 0.0018, 0.001, young=0.45)
        x += rng.uniform(0.05, 0.065)
        side = -side


def hanging_spray(sp, o, rng):
    """Comb form: a twig across the top with shoots hanging down from it like a curtain."""
    main = curve(o + Vector((0.02, 0.93, 0)), Vector((1, -0.02, 0)), 0.96, rng.uniform(-0.06, 0.06), 14, rng)
    sp.shoot(main, rng, 0.004, 0.0018, young=0.1)
    lens = polyline(main)
    x = 0.05
    while x < 0.95:
        p, _ = at(main, lens, x * lens[-1])
        lean = rng.uniform(-0.25, 0.1)
        ln = min(rng.uniform(0.5, 0.86), p.y - o.y - 0.04)
        dirn = Vector((math.sin(lean), -math.cos(lean), 0))
        sh = curve(p, dirn, ln, rng.uniform(-0.25, 0.25), 9, rng)
        sh = [v for v in sh if o.x + 0.02 < v.x < o.x + 0.98] or sh[:2]
        if len(sh) >= 2:
            sp.shoot(sh, rng, 0.0026, 0.0011, young=0.25)
            sl = polyline(sh)
            f, s2 = 0.15, 1
            while f < 0.8:
                q, tq = at(sh, sl, f * sl[-1])
                a2 = math.atan2(tq.y, tq.x) + s2 * 0.7
                sub = curve(q, Vector((math.cos(a2), math.sin(a2), 0)), rng.uniform(0.05, 0.09), 0.0, 3, rng)
                if all(o.x + 0.02 < v.x < o.x + 0.98 and v.y > o.y + 0.02 for v in sub):
                    sp.shoot(sub, rng, 0.0015, 0.0009, young=0.5)
                f += rng.uniform(0.08, 0.12)
                s2 = -s2
        x += rng.uniform(0.035, 0.05)


def build_atlas():
    reset()
    rng = random.Random(SEED)
    alb = emission_attr_material("NeedleAlbedo")
    nrm = normal_material("NeedleNormal")
    sp = Spray()
    for tile in range(4):
        o = Vector(((tile % 2) * 1.0, (tile // 2) * 1.0, 0))
        (flat_spray if tile in (0, 2) else hanging_spray)(sp, o, rng)
    ob = sp.finish("Sprays", alb)
    print("ATLAS sprays: %d faces" % len(ob.data.polygons))
    ortho_camera((1.0, 1.0, 5.0), (0, 0, 0), 2.0, (ATLAS, ATLAS))
    render(RAW / "atlas_albedo.png")
    ob.data.materials[0] = nrm
    view("Raw")
    bpy.context.scene.cycles.samples = 16
    render(RAW / "atlas_normal.png")


# ---------------------------------------------------------------- 2. the tree

def trunk_point(z, seed):
    return Vector((0.06 * math.sin(z * 0.37 + seed), 0.05 * math.cos(z * 0.29 + seed * 1.7), z))


def trunk_radius(z):
    return 0.24 * max(1.0 - z / H, 0.0) ** 1.1 + 0.012 + 0.1 * math.exp(-z * 2.5)


def envelope(t):
    # Longest branch at crown-height fraction t: a cone that bellies slightly, like #1.
    return 0.35 + 3.0 * (1.0 - t) ** 0.95


def make_branch(rng, z, az, major, seed):
    t = min(max((z - CROWN_BASE) / (H - CROWN_BASE), 0.0), 1.0)
    L = envelope(t) * (rng.uniform(0.85, 1.08) if major else rng.uniform(0.4, 0.65))
    if t < 0.06:
        L *= 0.85
    d = Vector((math.cos(az), math.sin(az), 0))
    e0 = math.radians(-34 + 66 * t) + rng.uniform(-0.1, 0.1)    # low branches droop, high ones rise
    curl = math.radians(42 - 18 * t) * rng.uniform(0.8, 1.2)     # tips turn up
    sag = math.radians(14) * (1 - t)
    start = trunk_point(z, seed)
    p = start + d * trunk_radius(z) * 0.8
    pts = [start.copy(), p.copy()]
    n = 7
    az_w = az
    for i in range(1, n + 1):
        s = i / n
        e = e0 + curl * s ** 2.4 - sag * math.sin(math.pi * s)
        az_w += rng.uniform(-0.07, 0.07)
        hd = Vector((math.cos(az_w), math.sin(az_w), 0))
        p = p + (hd * math.cos(e) + UP * math.sin(e)) * (L / n)
        pts.append(p.copy())
    return {"pts": pts, "lens": polyline(pts), "L": L, "t": t, "z": z, "major": major,
            "r0": 0.012 + 0.032 * L / 4.0}


def skeleton(seed):
    rng = random.Random(seed)
    branches = []
    z = CROWN_BASE
    phase = rng.uniform(0, math.tau)
    while z < H - 0.45:
        t = (z - CROWN_BASE) / (H - CROWN_BASE)
        n = rng.choice((4, 5, 5, 6))
        phase += 2.39996                      # golden angle between whorls
        for k in range(n):
            az = phase + k * math.tau / n + rng.uniform(-0.3, 0.3)
            branches.append(make_branch(rng, z + rng.uniform(-0.04, 0.04), az, True, seed))
        step = rng.uniform(0.36, 0.5) * (0.85 + 0.35 * (1 - t))
        if t < 0.88:
            for k in range(2):
                zz = z + step * (k + 1) / 3
                branches.append(make_branch(rng, zz, rng.uniform(0, math.tau), False, seed))
        z += step
    # A few dead stubs below the crown.
    for k in range(6):
        zz = rng.uniform(0.7, CROWN_BASE)
        b = make_branch(rng, zz, rng.uniform(0, math.tau), False, seed)
        b["L"] *= 0.35
        b["pts"] = [b["pts"][0]] + [b["pts"][0].lerp(q, 0.35) for q in b["pts"][1:]]
        b["lens"] = polyline(b["pts"])
        b["dead"] = True
        branches.append(b)
    return branches


LODS = [
    # card: card length (m) before branch scaling; step: spacing in card lengths;
    # keep: chance each side spray is kept; curtain: chance of a hanging curtain at a station;
    # grid: vertices along x across each card; minor: include inter-whorl branches; tube: branch sides.
    {"card": 1.05, "step": 0.5, "keep": 1.0, "curtain": 0.95, "grid": (3, 3), "cgrid": (2, 3), "minor": True, "tube": 4, "trunk": 8},
    {"card": 1.6, "step": 0.6, "keep": 0.95, "curtain": 0.85, "grid": (2, 2), "cgrid": (2, 2), "minor": False, "tube": 0, "trunk": 6},
    {"card": 2.6, "step": 0.7, "keep": 0.9, "curtain": 0.7, "grid": (2, 2), "cgrid": (2, 2), "minor": False, "tube": 0, "trunk": 4},
]


class TreeMesh:
    def __init__(self):
        self.bm = bmesh.new()
        self.col = self.bm.verts.layers.float_color.new("Col")
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.custom = {}          # vert -> custom normal (foliage only)

    def face(self, vs, uvs, mat):
        f = self.bm.faces.new(vs)
        f.material_index = mat
        f.smooth = True
        for loop, uv in zip(f.loops, uvs):
            loop[self.uv].uv = uv
        return f

    def tube(self, pts, r0, r1, sides, ao_fn, v_scale=1.2):
        lens = polyline(pts)
        rings = []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            _, a, b = frame(t)
            r = r0 + (r1 - r0) * lens[i] / max(lens[-1], 1e-9)
            ring = []
            for k in range(sides + 1):
                ang = k * math.tau / sides
                v = self.bm.verts.new(p + (a * math.cos(ang) + b * math.sin(ang)) * r)
                g = ao_fn(v.co)
                v[self.col] = (g, g, g, 1)
                ring.append((v, k / sides * max(1, round(r * 12)), lens[i] / v_scale))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for k in range(sides):
                a0, a1 = rings[i][k], rings[i][k + 1]
                b0, b1 = rings[i + 1][k], rings[i + 1][k + 1]
                self.face((a0[0], a1[0], b1[0], b0[0]),
                          ((a0[1], a0[2]), (a1[1], a1[2]), (b1[1], b1[2]), (b0[1], b0[2])), 0)

    def card(self, rows, uv_rect, normal_fn, color):
        """rows: grid of positions [j][i] (j across 0..1 = bottom..top of the tile, i along 0..1)."""
        u0, v0, du, dv = uv_rect
        nj, ni = len(rows), len(rows[0])
        verts = []
        for j in range(nj):
            line = []
            for i in range(ni):
                p = rows[j][i]
                v = self.bm.verts.new(p)
                v[self.col] = color(p)
                self.custom[v] = normal_fn(p)
                line.append((v, (u0 + du * i / (ni - 1), v0 + dv * j / (nj - 1))))
            verts.append(line)
        for j in range(nj - 1):
            for i in range(ni - 1):
                q = (verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i])
                self.face([x[0] for x in q], [x[1] for x in q], 1)


def tile_rect(tile):
    m = 0.004
    return ((tile % 2) * 0.5 + m, (tile // 2) * 0.5 + m, 0.5 - 2 * m, 0.5 - 2 * m)


def crown_radius(z):
    t = min(max((z - CROWN_BASE) / (H - CROWN_BASE), 0.0), 1.0)
    return max(envelope(t) * 0.92, 0.45)


def foliage_normal(p, card_n):
    out = Vector((p.x, p.y, 0))
    if out.length < 0.05:
        out = Vector((0, 0, 1))
    out = out.normalized() + UP * 0.45
    cn = card_n if card_n.dot(out) >= 0 else -card_n
    return (out.normalized() * 0.8 + cn * 0.2).normalized()


def crown_ao(p):
    radial = Vector((p.x, p.y, 0)).length / crown_radius(p.z)
    ao = 0.3 + 0.7 * min(radial, 1.0) ** 1.3
    ao *= 0.72 + 0.28 * min(p.z / (H * 0.55), 1.0)
    return min(ao, 1.0)


def build_tree(branches, lod, seed, name):
    cfg = LODS[lod]
    rng = random.Random(seed * 100 + lod)
    tm = TreeMesh()
    bark_ao = lambda p: 0.3 + 0.35 * min(p.z / H, 1.0)    # the trunk stands in the crown's shade
    # Trunk, through to the top of the leader.
    zs = [0.0, 0.25, 0.6] + [1.2 + k * (H - 1.2) / 10 for k in range(11)]
    tm.tube([trunk_point(z, seed) for z in zs[:-1]] + [trunk_point(H + 0.2, seed)],
            trunk_radius(0), 0.012, cfg["trunk"], bark_ao)
    for b in branches:
        if not b["major"] and not cfg["minor"] and not b.get("dead"):
            continue
        if cfg["tube"] and (b["L"] > 0.9 or b.get("dead")):
            tm.tube(b["pts"], b["r0"], 0.006, cfg["tube"], crown_ao, v_scale=0.6)
        if b.get("dead"):
            continue
        L, t = b["L"], b["t"]
        size = cfg["card"] * (0.6 + 0.35 * min(L, 4.0) / 4.0) * (1.0 if b["major"] else 0.8)
        s = 0.26 * (1 - t) + 0.05                   # bare inner part of the branch
        while s < 0.97:
            p, tan = at(b["pts"], b["lens"], s * b["lens"][-1])
            var = rng.random()
            colf = lambda q, var=var: (crown_ao(q), var, 1.0, 1.0)
            # Sprays lying along the branch, fanning out to both sides.
            for sgn in (-1, 1):
                if rng.random() > cfg["keep"]:
                    continue
                yaw = sgn * rng.uniform(0.3, 0.75)
                u = (Matrix.Rotation(yaw, 3, UP) @ tan).normalized()
                u.z = u.z * 0.6 + rng.uniform(-0.05, 0.12)
                u.normalize()
                side = UP.cross(u).normalized()
                roll = rng.uniform(-0.35, 0.35)
                side = (Matrix.Rotation(roll, 3, u) @ side).normalized()
                n = u.cross(side).normalized()
                if n.z < 0:
                    n, side = -n, -side
                ln, w = size * rng.uniform(0.85, 1.15), size * 0.8
                ni, nj = cfg["grid"]
                rows = []
                for j in range(nj):
                    bj = j / (nj - 1) - 0.5
                    row = []
                    for i in range(ni):
                        a = i / (ni - 1)
                        q = p + u * (a * ln) + side * (bj * w) - UP * (0.18 * ln * a * a) - n * (0.18 * w * bj * bj)
                        row.append(q)
                    rows.append(row)
                tm.card(rows, tile_rect(rng.choice((0, 2))), lambda q, n=n: foliage_normal(q, n), colf)
            # Curtains of hanging shoots under the lower and middle branches.
            if t < 0.82 and rng.random() < cfg["curtain"]:
                hz = Vector((tan.x, tan.y, 0))
                if hz.length > 1e-3:
                    # The top edge follows the branch's slope (no level "blinds"), dropped a little
                    # below it and turned at random, each curtain splayed outward its own amount.
                    hz = (Matrix.Rotation(rng.uniform(-0.6, 0.6), 3, UP) @ hz.normalized())
                    hz = (hz + UP * (tan.z * rng.uniform(0.6, 1.3) + rng.uniform(-0.15, 0.15))).normalized()
                    out = Vector((p.x, p.y, 0)).normalized()
                    w = size * rng.uniform(0.8, 1.3)
                    hang = size * (0.7 + 0.75 * (1 - t)) * rng.uniform(0.7, 1.3)
                    p = p - UP * (rng.uniform(0.0, 0.12) * size) + out * rng.uniform(-0.1, 0.15) * size
                    splay = rng.uniform(0.1, 0.38)
                    n = UP.cross(hz).normalized()
                    ni, nj = cfg["cgrid"]
                    rows = []
                    for j in range(nj):
                        c = 1.0 - j / (nj - 1)          # j = 0 is the bottom of the tile
                        row = []
                        for i in range(ni):
                            a = i / (ni - 1) - 0.5
                            q = p + hz * (a * w) - UP * (c * hang) + out * (c * c * hang * splay)
                            row.append(q)
                        rows.append(row)
                    tm.card(rows, tile_rect(rng.choice((1, 3))), lambda q, n=n: foliage_normal(q, n), colf)
            s += cfg["step"] * size / max(L, 0.3)
    # The leader: a few upright sprays round the top.
    for k in range(3 if lod < 2 else 2):
        az = k * math.tau / 3 + rng.uniform(-0.2, 0.2)
        d = Vector((math.cos(az), math.sin(az), 0))
        n = d
        side = UP.cross(d).normalized()
        top = trunk_point(H, seed)
        base = top - UP * 1.3
        w = 0.5 if lod == 0 else 0.7
        rows = [[base + side * (bj * w) + UP * (a * 1.5) + d * (0.06 * (1 - a)) for a in (0.0, 0.5, 1.0)]
                for bj in (-0.5, 0.0, 0.5)]
        tm.card(rows, tile_rect(0), lambda q, n=n: foliage_normal(q, n),
                lambda q: (crown_ao(q), 0.5, 1.0, 1.0))
    return finish_tree(tm, name)


def finish_tree(tm, name):
    me = bpy.data.meshes.new(name)
    custom = tm.custom
    tm.bm.verts.index_update()
    normals_by_index = {v.index: n for v, n in custom.items()}
    tm.bm.to_mesh(me)
    tm.bm.free()
    loop_normals = []
    for loop in me.loops:
        n = normals_by_index.get(loop.vertex_index)
        loop_normals.append(tuple(n) if n is not None else (0.0, 0.0, 0.0))
    me.normals_split_custom_set(loop_normals)
    me.color_attributes.active_color = me.color_attributes["Col"]
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


# ---------------------------------------------------------------- 3. impostor

def impostor_scale(branches):
    reach = max(Vector((p.x, p.y, 0)).length for b in branches for p in b["pts"]) + 0.8
    return max((H + 0.6) * 1.02, reach * 2 * 2 * 1.02)


def build_impostor(scale, seed):
    """Three crossed quads 60 degrees apart, the tree's own picture on each."""
    tm = TreeMesh()
    w, h = scale * IMP_W / IMP_H, scale
    z0 = -0.15
    for k in range(3):
        az = k * math.pi / 3
        d = Vector((math.cos(az), math.sin(az), 0))
        rows = []
        for j in range(4):
            row = []
            for i in range(3):
                row.append(d * ((i / 2 - 0.5) * w) + UP * (z0 + h * j / 3))
            rows.append(row)

        def nfn(q, d=d):
            out = Vector((q.x, q.y, 0))
            base = out.normalized() if out.length > 0.05 else d.cross(UP)
            return (base + UP * 0.45).normalized()
        tm.card(rows, (0.0, 0.0, 1.0, 1.0), nfn, lambda q: (1.0, 0.5, 0.0, 1.0))
    return finish_tree(tm, "Spruce_LOD3")


# ---------------------------------------------------------------- main

def main():
    build_atlas()

    reset()
    branches = skeleton(SEED)
    bark = textured_emission_material("Bark", BARK_IMG, False)
    needles = textured_emission_material("Needles", RAW / "atlas_albedo.png", True)
    objs = []
    for lod in range(3):
        ob = build_tree(branches, lod, SEED, "Spruce_LOD%d" % lod)
        ob.data.materials.append(bark)
        ob.data.materials.append(needles)
        objs.append(ob)
        print("LOD%d: %d tris" % (lod, sum(len(p.vertices) - 2 for p in ob.data.polygons)))

    # Render LOD0 from the side, flat (albedo x AO), for the impostor.
    scale = impostor_scale(branches)
    for ob in objs[1:]:
        ob.hide_render = True
    ortho_camera((0, -60, -0.15 + scale / 2), (math.radians(90), 0, 0), scale, (IMP_W, IMP_H))
    bpy.context.scene.cycles.samples = 32
    view("Standard")
    render(RAW / "impostor_albedo.png")
    for ob in objs:
        ob.hide_render = False

    imp = build_impostor(scale, SEED)
    imp_mat = bpy.data.materials.new("Impostor")
    imp.data.materials.append(imp_mat)
    objs.append(imp)
    print("LOD3: %d tris, %.2f x %.2f m" % (sum(len(p.vertices) - 2 for p in imp.data.polygons), scale * IMP_W / IMP_H, scale))

    # Export the four LODs; the game supplies its own materials, so no images go in the file.
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    kw = dict(filepath=str(GLB), export_format="GLB", use_selection=True, export_apply=True,
              export_normals=True, export_texcoords=True)
    for k, v in (("export_vertex_color", "ACTIVE"), ("export_image_format", "NONE"),
                 ("export_all_vertex_colors", False)):
        try:
            bpy.ops.export_scene.gltf.get_rna_type().properties[k]
            kw[k] = v
        except KeyError:
            pass
    bpy.ops.export_scene.gltf(**kw)
    bpy.ops.wm.save_as_mainfile(filepath=str(RAW / "spruce_build.blend"))
    print("EXPORTED", GLB, "scale", scale)


main()
