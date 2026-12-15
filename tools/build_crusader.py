# SUPERSEDED: the soldier is now sculpted by tools/crusader/s1_body.py … s6_game.py (which writes
# soldier.glb). Running this old primitive-built version would overwrite the sculpted one.
# Crusader soldier: a rigged, realistic 1.80 m man-at-arms for the siege camp, after
# references/crusader-great-helm (the pitted great helm #1, the crusader harness #3) and
# references/orthodox-cross (#6 and the Burlingame spires): an Orthodox three-bar cross with the
# slanted foot bar, rising to the viewer's left, on the chest and on the shield.
#
#   great helm (flat top, eye slits either side of a cross-shaped reinforcement, breathing holes,
#   rivets) over a mail coif, laminated spaulders, mail sleeves, gauntlets, an off-white linen
#   surcoat split front and back for riding, red belt, sword on the left hip, mail chausses,
#   knee cops, greaves and sabatons, a heater shield slung on the back and a spear.
#
# One skinned mesh on a humanoid armature (Hips, Spine, Chest, Neck, Head, UpperArm/ForeArm/Hand,
# Thigh/Shin/Foot, .L = the man's left = +X; he faces -Y in Blender, +Z in Godot).
# world/soldier.gd animates the bones procedurally (walk, idle, treadwheel).
#
# Run: blender --background --factory-startup --python tools/build_crusader.py
# Textures: tools/fetch_armour_textures.py (assets/textures/armour/).
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "assets/textures"
OUT = ROOT / "assets/models/camp/soldier.glb"
FRONT = -math.pi / 2          # angle of the man's front (-Y) in the lathe's x = cos a, y = sin a

# ---------------------------------------------------------------- scene, materials

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

_images = {}


def image(rel, data=False):
    if rel not in _images:
        img = bpy.data.images.load(str(TEX / rel))
        if data:
            img.colorspace_settings.name = "Non-Color"
        _images[rel] = img
    return _images[rel]


def material(name, albedo, normal=None, rough=None, rough_value=0.8, metal=0.0, normal_strength=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = image(albedo)
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    if normal:
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = image(normal, data=True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if rough:
        r = nt.nodes.new("ShaderNodeTexImage")
        r.image = image(rough, data=True)
        nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = rough_value
    bsdf.inputs["Metallic"].default_value = metal
    return m


MATS = {
    "steel": (material("Steel", "armour/steel_grey_albedo.png", "armour/steel_normal.png",
                       "armour/steel_rough.png", metal=1.0), 0.55),
    "mail": (material("Mail", "armour/mail_albedo.png", "armour/mail_normal.png", "armour/mail_rough.png",
                      metal=0.85, normal_strength=1.4), 0.16),
    "linen": (material("Surcoat", "armour/linen_white_albedo.png", "fabric/rough_linen_normal.png",
                       rough_value=0.95), 0.45),
    "cross": (material("Cross", "armour/linen_red_albedo.png", "fabric/rough_linen_normal.png",
                       rough_value=0.95), 0.45),
    "leather": (material("Leather", "armour/leather_albedo.png", "armour/leather_normal.png",
                         "armour/leather_rough.png"), 0.35),
    "belt": (material("Belt", "armour/leather_red_albedo.png", "armour/leather_normal.png",
                      "armour/leather_rough.png"), 0.35),
    "wood": (material("Wood", "wood/weathered_planks_albedo.png", "wood/weathered_planks_normal.png",
                      rough_value=0.85), 1.2),
}
_lining = bpy.data.materials.new("Lining")
_lining.use_nodes = True
_b = next(n for n in _lining.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
_b.inputs["Base Color"].default_value = (0.018, 0.016, 0.014, 1)
_b.inputs["Roughness"].default_value = 1.0
MATS["dark"] = (_lining, 0.35)

# ---------------------------------------------------------------- armature

BONES = {
    # name: (head, tail, parent)
    "Hips": ((0, 0, 0.93), (0, 0, 1.05), None),
    "Spine": ((0, 0, 1.05), (0, 0, 1.25), "Hips"),
    "Chest": ((0, 0, 1.25), (0, 0, 1.47), "Spine"),
    "Neck": ((0, 0, 1.47), (0, 0, 1.58), "Chest"),
    "Head": ((0, 0, 1.58), (0, 0, 1.83), "Neck"),
}
for s, x in (("L", 1.0), ("R", -1.0)):
    BONES.update({
        f"UpperArm.{s}": ((0.2 * x, 0, 1.44), (0.225 * x, 0.01, 1.16), "Chest"),
        f"ForeArm.{s}": ((0.225 * x, 0.01, 1.16), (0.24 * x, -0.02, 0.91), f"UpperArm.{s}"),
        f"Hand.{s}": ((0.24 * x, -0.02, 0.91), (0.245 * x, -0.035, 0.80), f"ForeArm.{s}"),
        f"Thigh.{s}": ((0.095 * x, 0, 0.93), (0.1 * x, -0.005, 0.5), "Hips"),
        f"Shin.{s}": ((0.1 * x, -0.005, 0.5), (0.1 * x, 0.02, 0.09), f"Thigh.{s}"),
        f"Foot.{s}": ((0.1 * x, 0.02, 0.09), (0.1 * x, -0.13, 0.025), f"Shin.{s}"),
    })

arm_data = bpy.data.armatures.new("CrusaderRig")
rig = bpy.data.objects.new("Crusader", arm_data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for name, (h, t, parent) in BONES.items():
    eb = arm_data.edit_bones.new(name)
    eb.head, eb.tail = Vector(h), Vector(t)
    eb.roll = 0.0
    if parent:
        eb.parent = arm_data.edit_bones[parent]
        eb.use_connect = (Vector(h) - arm_data.edit_bones[parent].tail).length < 1e-4
bpy.ops.object.mode_set(mode="OBJECT")


def seg_dist(p, a, b):
    a, b = Vector(a), Vector(b)
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


# ---------------------------------------------------------------- parts
# Every part is a bmesh with UVs in metres / tile, a material key and the bones it may follow.
# Weights: inverse distance^6 to the allowed bones (smooth joints), or one bone (rigid).

PARTS = []


def add_part(bm, mat_key, bones, rigid=False, smooth=True, bias=None):
    PARTS.append((bm, mat_key, bones, rigid, smooth, bias))
    return bm


def lathe(rings, segs, mat_key, a0=0.0, a1=2 * math.pi, closed=True, cap_top=False, cap_bottom=False,
          center=(0.0, 0.0), uv_tile=None):
    """rings: list of (z, fn) where fn(a) -> (x, y) offset from `center`. Rings run bottom to top."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    tile = uv_tile or MATS[mat_key][1]
    n = segs if closed else segs + 1
    grid = []
    for z, fn in rings:
        row = []
        for i in range(n):
            a = a0 + (a1 - a0) * i / segs
            x, y = fn(a)
            row.append(bm.verts.new((center[0] + x, center[1] + y, z)))
        grid.append(row)
    # arc length per column for U, height for V
    vcoord = [0.0]
    for r in range(1, len(grid)):
        vcoord.append(vcoord[-1] + (grid[r][0].co - grid[r - 1][0].co).length)
    for r in range(len(grid) - 1):
        u = 0.0
        cols = segs
        for i in range(cols):
            j = (i + 1) % n if closed else i + 1
            a, b, c, d = grid[r][i], grid[r][j], grid[r + 1][j], grid[r + 1][i]
            f = bm.faces.new((a, b, c, d))
            du = (b.co - a.co).length
            for loop, (uu, vv) in zip(f.loops, ((u, vcoord[r]), (u + du, vcoord[r]), (u + du, vcoord[r + 1]),
                                                (u, vcoord[r + 1]))):
                loop[uvl].uv = (uu / tile, vv / tile)
            u += du
    for cap, row in ((cap_top, grid[-1]), (cap_bottom, grid[0])):
        if cap and closed:
            mid = bm.verts.new(sum((v.co for v in row), Vector()) / len(row))
            for i in range(n):
                tri = (row[i], row[(i + 1) % n], mid) if cap is cap_top else (row[(i + 1) % n], row[i], mid)
                f = bm.faces.new(tri)
                for loop in f.loops:
                    loop[uvl].uv = (loop.vert.co.x / tile, loop.vert.co.y / tile)
    bm.normal_update()
    return bm


def ellipse(rx, ry, bulge=None):
    def fn(a):
        k = 1.0 + (bulge(a) if bulge else 0.0)
        return rx * math.cos(a) * k, ry * math.sin(a) * k
    return fn


def lerp(a, b, t):
    return a + (b - a) * t


def front_weight(a, power=6):
    return max(0.0, math.cos(a - FRONT)) ** power


def transform(bm, m):
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)
    return bm


def merge(*bms):
    out = bmesh.new()
    for b in bms:
        tmp = bpy.data.meshes.new("tmp")
        b.to_mesh(tmp)
        out.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
    return out


# ---- surcoat: torso (belted at the waist) and a skirt split front and back for the legs
SURCOAT = [  # z, rx, ry
    (0.80, 0.205, 0.148), (0.88, 0.19, 0.137), (0.95, 0.178, 0.13), (1.01, 0.158, 0.113),
    (1.05, 0.154, 0.11), (1.10, 0.162, 0.114), (1.18, 0.172, 0.121), (1.26, 0.186, 0.131),
    (1.33, 0.192, 0.133), (1.39, 0.196, 0.127), (1.44, 0.19, 0.115), (1.475, 0.16, 0.095),
]


def gather(z):
    # Linen gathered by the belt: small folds just above and below it.
    return 0.012 * math.exp(-((z - 1.03) / 0.08) ** 2)


rings = []
for z, rx, ry in SURCOAT:
    g = gather(z)
    rings.append((z, ellipse(rx, ry, lambda a, g=g: g * math.sin(11 * a))))
torso = lathe(rings, 72, "linen", cap_top=False)
add_part(torso, "linen", ["Hips", "Spine", "Chest"])

for side, (a0, a1) in (("L", (FRONT + math.pi - 0.0, FRONT + 2 * math.pi)), ("R", (FRONT, FRONT + math.pi))):
    # left half spans the +X side from back to front; right half the -X side
    pass
SKIRT_Z = [0.80, 0.74, 0.67, 0.6, 0.53, 0.46, 0.42]


def skirt_half(left):
    rings = []
    for z in SKIRT_Z:
        t = (0.80 - z) / 0.38                      # 0 at the top of the slits, 1 at the hem
        rx, ry = lerp(0.205, 0.262, t ** 0.8), lerp(0.148, 0.19, t ** 0.8)
        gap = 0.02 + 0.16 * t                     # the slits open toward the hem
        folds = lambda a, t=t: 0.07 * t * math.sin(9 * a + 0.6) + 0.025 * t * math.sin(23 * a)
        rings.append((z, ellipse(rx, ry, folds), gap))
    rings.reverse()                                # bottom to top
    if left:   # +X side: from the front slit round to the back slit
        a0, a1 = FRONT, FRONT + math.pi
    else:
        a0, a1 = FRONT + math.pi, FRONT + 2 * math.pi
    # per-ring angular gap: build with a fixed column count and squeeze the ends
    segs = 36
    out = []
    for z, fn, gap in rings:
        def g(a, fn=fn, gap=gap, a0=a0, a1=a1):
            s = (a - a0) / (a1 - a0)
            aa = lerp(a0 + gap, a1 - gap, s)
            return fn(aa)
        out.append((z, g))
    return lathe(out, segs, "linen", a0=a0, a1=a1, closed=False)


for left in (True, False):
    s = "L" if left else "R"
    add_part(skirt_half(left), "linen", ["Hips", f"Thigh.{s}"],
             bias=lambda p, s=s: {f"Thigh.{s}": max(0.0, (0.8 - p.z) / 0.38) * 0.55})

# ---- Orthodox cross: short top bar, long main bar, slanted foot bar rising to the viewer's left
def orthodox_cross(height, cx, cz, plane_y, thick_ratio=0.12, step=0.008):
    h = height
    w = thick_ratio * h
    bars = [  # (x0, x1, z_left, z_right, half thickness)   z measured down from the top
        (-w / 2, w / 2, 0.0, 0.0, None),          # the post, full height (rectangle)
        (-0.22 * h, 0.22 * h, 0.13 * h, 0.13 * h, w * 0.45),
        (-0.42 * h, 0.42 * h, 0.32 * h, 0.32 * h, w * 0.5),
        (-0.25 * h, 0.25 * h, 0.86 * h, 0.66 * h, w * 0.45),   # ~22 deg; viewer's left (+x here, see below) higher
    ]
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    tile = MATS["cross"][1]
    for k, (x0, x1, zl, zr, ht) in enumerate(bars):
        nx = max(2, int((x1 - x0) / step))
        if ht is None:
            nz = max(2, int(h / step))
            pts = [[(lerp(x0, x1, i / nx), lerp(0, h, j / nz)) for i in range(nx + 1)] for j in range(nz + 1)]
        else:
            nz = 3
            pts = [[(lerp(x0, x1, i / nx), lerp(zl, zr, i / nx) + lerp(-ht, ht, j / nz)) for i in range(nx + 1)]
                   for j in range(nz + 1)]
        # The man faces -Y: the viewer looking at his chest sees +X on the viewer's RIGHT... so flip x
        # so the higher end of the foot bar is on the viewer's left (the man's right, -X).
        vs = [[bm.verts.new((cx - x, plane_y - 0.0005 * k, cz - zz)) for x, zz in row] for row in pts]
        for j in range(len(vs) - 1):
            for i in range(len(vs[0]) - 1):
                f = bm.faces.new((vs[j][i], vs[j + 1][i], vs[j + 1][i + 1], vs[j][i + 1]))
                for loop in f.loops:
                    loop[uvl].uv = (loop.vert.co.x / tile, loop.vert.co.z / tile)
    bm.normal_update()
    return bm


# ---- belt with buckle and hanging tail
belt = lathe([(1.015, ellipse(0.166, 0.121)), (1.055, ellipse(0.163, 0.119))], 64, "belt")
add_part(belt, "belt", ["Hips", "Spine"])
buckle = lathe([(1.005, ellipse(0.028, 0.008)), (1.065, ellipse(0.028, 0.008))], 16, "steel",
               center=(0.0, -0.128), cap_top=True, cap_bottom=True)
add_part(buckle, "steel", ["Hips"], rigid=True)
tail = lathe([(z, ellipse(0.017, 0.005)) for z in (0.86, 0.93, 1.01)], 12, "belt", center=(0.03, -0.126))
add_part(tail, "belt", ["Hips"], rigid=True)

# ---- sword on the left hip: scabbard hanging back from the belt, hilt up and forward
def capsule_along(p0, p1, r0, r1, segs, mat_key, n=6, cap=True):
    p0, p1 = Vector(p0), Vector(p1)
    axis = (p1 - p0)
    length = axis.length
    rings = [(length * i / n, ellipse(lerp(r0, r1, i / n), lerp(r0, r1, i / n) * 0.55)) for i in range(n + 1)]
    bm = lathe(rings, segs, mat_key, cap_top=cap, cap_bottom=cap)
    rot = Vector((0, 0, 1)).rotation_difference(axis.normalized()).to_matrix().to_4x4()
    return transform(bm, Matrix.Translation(p0) @ rot)


scab_top, scab_bot = Vector((0.17, 0.035, 1.0)), Vector((0.215, 0.17, 0.2))
add_part(capsule_along(scab_bot, scab_top, 0.016, 0.027, 14, "leather"), "leather", ["Hips"], rigid=True)
d = (scab_top - scab_bot).normalized()
add_part(capsule_along(scab_bot - d * 0.01, scab_bot + d * 0.07, 0.019, 0.019, 12, "steel", 2), "steel",
         ["Hips"], rigid=True)                                            # chape
hilt0 = scab_top + d * 0.005
add_part(capsule_along(hilt0 - Vector((0.07, 0, 0)), hilt0 + Vector((0.07, 0, 0)), 0.009, 0.009, 10, "steel", 2),
         "steel", ["Hips"], rigid=True)                                    # crossguard
add_part(capsule_along(hilt0, hilt0 + d * 0.11, 0.014, 0.013, 10, "leather", 3), "leather", ["Hips"], rigid=True)
pom = hilt0 + d * 0.13
add_part(capsule_along(pom - Vector((0.012, 0, 0)), pom + Vector((0.012, 0, 0)), 0.024, 0.024, 16, "steel", 1),
         "steel", ["Hips"], rigid=True)                                    # wheel pommel

# ---- mail coif / collar under the helm, spreading over the shoulders
coif = lathe([(1.37, ellipse(0.245, 0.16)), (1.42, ellipse(0.215, 0.15)), (1.47, ellipse(0.16, 0.13)),
              (1.52, ellipse(0.122, 0.115)), (1.56, ellipse(0.105, 0.105))], 64, "mail")
add_part(coif, "mail", ["Chest", "Neck"])

# ---- spaulders: four overlapping curved lames, each a band of a dome over the shoulder joint,
# the upper lames tucked under the coif's edge, each lower one a little wider and lapping the next.
def lame(centre, axis_out, r, th0, th1, ph_span, nth=4, nph=24):
    """A band of a sphere around `centre` between polar angles th0..th1 measured from `axis_out`
    (tilted up), spanning +-ph_span around it (front to back over the outside of the arm)."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    tile = MATS["steel"][1]
    up = Vector((0, 0, 1))
    w = axis_out.normalized()
    u = up - w * up.dot(w)
    u.normalize()
    v = w.cross(u)
    rows = []
    for i in range(nth + 1):
        th = lerp(th0, th1, i / nth)
        row = []
        for j in range(nph + 1):
            ph = lerp(-ph_span, ph_span, j / nph)
            d = w * math.cos(th) + (u * math.cos(ph) + v * math.sin(ph)) * math.sin(th)
            row.append(bm.verts.new(centre + d * r))
        rows.append(row)
    for i in range(nth):
        for j in range(nph):
            f = bm.faces.new((rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]))
            for loop in f.loops:
                loop[uvl].uv = ((loop.vert.co.y + loop.vert.co.x) / tile, loop.vert.co.z / tile)
    bm.normal_update()
    return bm


for s, x in (("L", 1.0), ("R", -1.0)):
    c = Vector((0.185 * x, 0.0, 1.42))
    axis = Vector((0.0, 0.0, 1.0))                     # lames run down from the top of the shoulder
    for k in range(4):
        th0 = 0.25 + k * 0.33
        bm = lame(c, Vector((0.35 * x, 0, 1)), 0.112 + 0.006 * k, th0, th0 + 0.42, 1.25 + 0.1 * k)
        add_part(bm, "steel", ["Chest", f"UpperArm.{s}"],
                 bias=lambda p, s=s, k=k: {f"UpperArm.{s}": 0.25 + 0.18 * k})

# ---- arms: mail sleeves, gauntlets
for s, x in (("L", 1.0), ("R", -1.0)):
    sh, el, wr = (Vector(BONES[f"UpperArm.{s}"][0]), Vector(BONES[f"ForeArm.{s}"][0]),
                  Vector(BONES[f"Hand.{s}"][0]))
    sleeve = []
    for t, r in ((0.0, 0.066), (0.25, 0.062), (0.5, 0.057), (0.75, 0.052), (0.95, 0.05)):
        c = sh.lerp(el, t)
        sleeve.append((c, r))
    for t, r in ((0.08, 0.05), (0.35, 0.048), (0.65, 0.043), (0.9, 0.04)):
        sleeve.append((el.lerp(wr, t), r))
    rings = [(c.z, (lambda a, r=r, c=c: (c.x - 0 + r * math.cos(a) - (c.x), (c.y + r * 0.92 * math.sin(a))))) for c, r in sleeve]
    # lathe() offsets from `center`; feed absolute x via the closure (center 0)
    rings = [(c.z, (lambda a, r=r, c=c: (c.x + r * math.cos(a), c.y + r * 0.92 * math.sin(a)))) for c, r in sleeve]
    rings.reverse()
    add_part(lathe(rings, 32, "mail"), "mail", ["Chest", f"UpperArm.{s}", f"ForeArm.{s}"])
    # gauntlet: flared steel cuff, then the back of the hand and curled fingers (a closed fist)
    cuff = [(0.98, 0.047), (0.95, 0.052), (0.915, 0.058), (0.9, 0.05)]
    rings = [(z, (lambda a, r=r, z=z: (wr.x + r * math.cos(a), wr.y + 0.004 + r * 0.9 * math.sin(a)))) for z, r in cuff]
    rings.reverse()
    add_part(lathe(rings, 32, "steel", cap_bottom=False), "steel", [f"ForeArm.{s}", f"Hand.{s}"])
    fist = [(0.898, 0.045, 0.032), (0.87, 0.05, 0.036), (0.84, 0.052, 0.042), (0.81, 0.05, 0.045),
            (0.79, 0.042, 0.04), (0.777, 0.025, 0.025)]
    rings = [(z, (lambda a, rx=rx, ry=ry, z=z: (wr.x + rx * math.cos(a) * 0.75,
                                                 wr.y - 0.012 + ry * math.sin(a) * (1.25 if math.sin(a) < 0 else 0.9))))
             for z, rx, ry in fist]
    rings.reverse()
    add_part(lathe(rings, 28, "steel", cap_bottom=True, cap_top=True), "steel", [f"Hand.{s}"], rigid=True)

# ---- legs: mail chausses, knee cops, greaves, sabatons
for s, x in (("L", 1.0), ("R", -1.0)):
    hip, knee, ank = (Vector(BONES[f"Thigh.{s}"][0]), Vector(BONES[f"Shin.{s}"][0]), Vector(BONES[f"Foot.{s}"][0]))
    rings = []
    for t, r in ((0.0, 0.09), (0.2, 0.086), (0.45, 0.078), (0.7, 0.068), (0.92, 0.06), (1.05, 0.056)):
        c = hip.lerp(knee, t)
        rings.append((c.z, (lambda a, r=r, c=c: (c.x + r * math.cos(a), c.y + r * 0.95 * math.sin(a)))))
    rings.reverse()
    add_part(lathe(rings, 32, "mail"), "mail", ["Hips", f"Thigh.{s}", f"Shin.{s}"])
    # knee cop: a dome over the front of the knee with a small fan on the outside
    cop = lathe([(0.0, ellipse(0.062, 0.05)), (0.035, ellipse(0.058, 0.046)), (0.06, ellipse(0.04, 0.033)),
                 (0.072, ellipse(0.015, 0.012))], 32, "steel", a0=0.0, a1=math.pi, closed=False)
    transform(cop, Matrix.Translation(knee + Vector((0, -0.018, 0))) @ Matrix.Rotation(math.pi / 2, 4, "X")
              @ Matrix.Rotation(math.pi, 4, "Z"))
    add_part(cop, "steel", [f"Thigh.{s}", f"Shin.{s}"], bias=lambda p, s=s: {f"Shin.{s}": 0.3})
    # greave: plate round the shin, swelling at the calf
    rings = []
    for t, r, ry in ((0.06, 0.054, 0.05), (0.3, 0.058, 0.062), (0.55, 0.052, 0.055), (0.8, 0.045, 0.045), (0.97, 0.042, 0.042)):
        c = knee.lerp(ank, t)
        rings.append((c.z, (lambda a, r=r, ry=ry, c=c: (c.x + r * math.cos(a), c.y + ry * math.sin(a)
                                                       + (0.008 if math.sin(a) > 0 else 0.0) * math.sin(a)))))
    rings.reverse()
    add_part(lathe(rings, 32, "steel"), "steel", [f"Shin.{s}"], rigid=True)
    # sabaton: lames from heel to toe; sections along Y
    bm = bmesh.new()
    sections = [(0.07, 0.045, 0.085), (0.04, 0.05, 0.1), (0.0, 0.052, 0.098), (-0.05, 0.05, 0.08),
                (-0.1, 0.045, 0.06), (-0.15, 0.037, 0.042), (-0.19, 0.026, 0.028), (-0.21, 0.012, 0.016)]
    rings = []
    for y, hw, hh in sections:
        rings.append((y, (lambda a, hw=hw, hh=hh: (hw * math.cos(a), hh * max(0.0, math.sin(a)) ** 0.8 - 0.006))))
    sab = lathe(rings, 24, "steel", cap_top=True, cap_bottom=True)
    # lathe built along Z: swing it to run along -Y, sole at the ground
    transform(sab, Matrix.Translation((ank.x, 0.0, 0.012)) @ Matrix.Rotation(math.pi / 2, 4, "X")
              @ Matrix.Rotation(math.pi, 4, "Y"))
    add_part(sab, "steel", [f"Foot.{s}", f"Shin.{s}"], bias=lambda p, s=s: {f"Shin.{s}": 0.0})

# ---- great helm: flat-topped, slightly tapered, a pointed face, eye slits either side of a
# cross-shaped reinforcement, breathing holes, brow band and rivets.
HELM_Z0, HELM_Z1 = 1.505, 1.81


def helm_ring(z):
    t = (z - HELM_Z0) / (HELM_Z1 - HELM_Z0)
    rx, ry = lerp(0.128, 0.117, t), lerp(0.14, 0.126, t)
    ridge = 0.03 * (1.0 - t) ** 0.7          # the face comes to a vertical ridge at the front

    def fn(a):
        k = front_weight(a, 10)
        return rx * math.cos(a), ry * math.sin(a) - ridge * k
    return fn


hz = [HELM_Z0 + (HELM_Z1 - HELM_Z0) * i / 28 for i in range(29)]
shell = lathe([(z, helm_ring(z)) for z in hz], 64, "steel", cap_top=True)
helm_ob_mesh = bpy.data.meshes.new("HelmTmp")
shell.to_mesh(helm_ob_mesh)
helm_ob = bpy.data.objects.new("HelmTmp", helm_ob_mesh)
scene.collection.objects.link(helm_ob)
helm_ob.data.materials.append(MATS["steel"][0])
helm_ob.data.materials.append(MATS["dark"][0])
mod = helm_ob.modifiers.new("solid", "SOLIDIFY")
mod.thickness = 0.004
mod.offset = -1
mod.use_rim = True
mod.material_offset = 1          # inner faces get the dark lining
bpy.context.view_layer.objects.active = helm_ob
bpy.ops.object.modifier_apply(modifier="solid")
print("HELM after solidify faces", len(helm_ob.data.polygons))
# make the shell a clean closed volume with outward normals, or the boolean treats it as inside-out
_bm = bmesh.new()
_bm.from_mesh(helm_ob.data)
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-5)
bmesh.ops.recalc_face_normals(_bm, faces=_bm.faces)
_bm.to_mesh(helm_ob.data)
_bm.free()

# cutters: two eye slits either side of the central bar, breathing holes on the lower face
cut = bmesh.new()
for sgn in (1, -1):
    for i in range(6):            # each slit is a chain of small boxes following the curve
        a = FRONT + sgn * (0.12 + 0.14 * i)
        c = Vector((0.14 * math.cos(a), 0.15 * math.sin(a), 1.637))
        geom = bmesh.ops.create_cube(cut, size=1.0)
        transform_m = Matrix.Translation(c) @ Matrix.Rotation(a + math.pi / 2, 4, "Z") @ Matrix.Diagonal((0.05, 0.09, 0.016, 1))
        bmesh.ops.transform(cut, matrix=transform_m, verts=geom["verts"])
    for row in range(4):
        for col in range(3 - (row % 2)):
            a = FRONT + sgn * (0.22 + 0.13 * col + 0.065 * (row % 2))
            z = 1.6 - row * 0.024
            c = Vector((0.14 * math.cos(a), 0.15 * math.sin(a), z))
            geom = bmesh.ops.create_cone(cut, cap_ends=True, segments=8, radius1=0.0055, radius2=0.0055, depth=0.1)
            m = Matrix.Translation(c) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Rotation(math.pi / 2, 4, "Y")
            bmesh.ops.transform(cut, matrix=m, verts=geom["verts"])
cut_mesh = bpy.data.meshes.new("Cut")
cut.to_mesh(cut_mesh)
cut_ob = bpy.data.objects.new("Cut", cut_mesh)
scene.collection.objects.link(cut_ob)
mod = helm_ob.modifiers.new("holes", "BOOLEAN")
mod.operation = "DIFFERENCE"
mod.object = cut_ob
mod.solver = "EXACT"
mod.use_hole_tolerant = True
mod.use_self = True
bpy.ops.object.modifier_apply(modifier="holes")
print("HELM after boolean faces", len(helm_ob.data.polygons))
bpy.data.objects.remove(cut_ob)

# cross-shaped reinforcement on the face: a vertical strap down the ridge and the brow band above
# the slits (the band already circles the helm); rivets along both bands
strap_rings = []
for z in [1.53 + 0.012 * i for i in range(20)]:
    fn = helm_ring(z)
    strap_rings.append((z, (lambda a, fn=fn: tuple(v * 1.06 for v in fn(a)))))
strap = lathe(strap_rings, 6, "steel", a0=FRONT - 0.09, a1=FRONT + 0.09, closed=False)
rivets = bmesh.new()
for z0, n in ((1.505, 26), (1.655, 26)):
    fn = helm_ring(z0 + 0.012)
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = fn(a)
        geom = bmesh.ops.create_icosphere(rivets, subdivisions=1, radius=0.0045)
        bmesh.ops.translate(rivets, vec=Vector((x * 1.075, y * 1.075, z0 + 0.015)), verts=geom["verts"])
# the domed top plate riveted over the crown, and the bottom rim and brow band
top = lathe([(HELM_Z1 - 0.004, ellipse(0.122, 0.131)), (HELM_Z1 + 0.006, ellipse(0.105, 0.113)),
             (HELM_Z1 + 0.011, ellipse(0.05, 0.054))], 64, "steel", cap_top=True)
bands = []
for z0 in (1.505, 1.655):
    band = lathe([(z0, helm_ring(z0 + 0.012)), (z0 + 0.03, helm_ring(z0 + 0.018))], 64, "steel")
    for v in band.verts:
        v.co.x *= 1.045
        v.co.y *= 1.045
    bands.append(band)
helm_bm = bmesh.new()
helm_bm.from_mesh(helm_ob.data)
print("HELM bm faces", len(helm_bm.faces))
helm_parts = [(helm_bm, None), (top, "steel"), (bands[0], "steel"), (bands[1], "steel"), (strap, "steel"),
              (rivets, "steel")]
bpy.data.objects.remove(helm_ob)
PARTS.append(("HELM", helm_parts, ["Head"]))

# ---- Orthodox cross sewn on the chest, conformed to the surcoat
chest_cross = orthodox_cross(0.27, 0.0, 1.365, -0.3)   # top bar just under the mail collar, foot above the belt
PARTS.append(("SHRINK", chest_cross, "cross", torso, 0.003, ["Spine", "Chest"]))

# ---- heater shield slung on the back on its guige strap, painted white with the red cross
def heater(w, h, curve_r):
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    tile = MATS["linen"][1]
    nx, nz = 16, 22
    vs = []
    for j in range(nz + 1):
        v = j / nz                                 # 0 top, 1 point
        half = w / 2 * (1.0 if v < 0.35 else math.cos((v - 0.35) / 0.65 * math.pi / 2) ** 0.85)
        row = []
        for i in range(nx + 1):
            x = lerp(-half, half, i / nx)
            y = curve_r - math.sqrt(max(curve_r ** 2 - x * x, 0.0))   # curved face
            row.append(bm.verts.new((x, y, -v * h)))
        vs.append(row)
    for j in range(nz):
        for i in range(nx):
            f = bm.faces.new((vs[j][i], vs[j][i + 1], vs[j + 1][i + 1], vs[j + 1][i]))
            for loop in f.loops:
                loop[uvl].uv = (loop.vert.co.x / tile, loop.vert.co.z / tile)
    bm.normal_update()
    return bm


shield = heater(0.56, 0.72, 0.75)
# hang it on the back: face outward (+Y), top at the shoulder blades, tilted a little
shield_m = (Matrix.Translation((0.03, 0.2, 1.43)) @ Matrix.Rotation(math.radians(8), 4, "Y")
            @ Matrix.Rotation(math.radians(-6), 4, "X") @ Matrix.Rotation(math.pi, 4, "Z"))
transform(shield, shield_m)
PARTS.append(("SHIELD", shield, shield_m))
guige = capsule_along((0.17, -0.11, 1.4), (-0.06, 0.19, 1.47), 0.012, 0.012, 6, "leather", 6, cap=False)
add_part(guige, "leather", ["Chest"], rigid=True)

# ---- spear in the right fist, upright: shaft, socket and a leaf-shaped head
hand_r = Vector(BONES["Hand.R"][0])
grip = Vector((hand_r.x - 0.002, hand_r.y - 0.03, 0.85))
add_part(capsule_along(grip - Vector((0, 0, 0.8)), grip + Vector((0, 0, 1.45)), 0.016, 0.0145, 10, "wood", 12),
         "wood", ["Hand.R"], rigid=True)
tip0 = grip + Vector((0, 0, 1.45))
add_part(capsule_along(tip0 - Vector((0, 0, 0.02)), tip0 + Vector((0, 0, 0.09)), 0.019, 0.016, 12, "steel", 3),
         "steel", ["Hand.R"], rigid=True)
leaf = lathe([(0.0, ellipse(0.012, 0.006)), (0.05, ellipse(0.032, 0.008)), (0.12, ellipse(0.03, 0.007)),
              (0.2, ellipse(0.016, 0.005)), (0.26, ellipse(0.002, 0.002))], 12, "steel", cap_top=True,
             center=(0.0, 0.0))
transform(leaf, Matrix.Translation(tip0 + Vector((0, 0, 0.085))))
add_part(leaf, "steel", ["Hand.R"], rigid=True)

# ---------------------------------------------------------------- assemble one skinned mesh

mesh = bpy.data.meshes.new("CrusaderMesh")
body = bpy.data.objects.new("CrusaderMesh", mesh)
scene.collection.objects.link(body)
mat_index = {}
for key, (m, _tile) in MATS.items():
    mat_index[key] = len(body.data.materials)
    body.data.materials.append(m)
groups = {name: body.vertex_groups.new(name=name) for name in BONES}

final = bmesh.new()
uv_final = final.loops.layers.uv.new("UVMap")
weights = []          # per vertex: {bone: w}
smooth_flags = []


def weights_for(p, bones, rigid, bias):
    if rigid or len(bones) == 1:
        return {bones[0]: 1.0}
    ws = {}
    for b in bones:
        h, t, _ = BONES[b]
        d = max(seg_dist(p, h, t), 0.01)
        ws[b] = 1.0 / d ** 6
    if bias:
        extra = bias(p)
        tot = sum(ws.values())
        for b in ws:
            ws[b] /= tot
        for b, w in extra.items():
            ws[b] = ws.get(b, 0.0) * (1.0 - w) + w
            for o in ws:
                if o != b:
                    ws[o] *= (1.0 - w)
    tot = sum(ws.values())
    return {b: w / tot for b, w in ws.items() if w / tot > 0.01}


def append(bm, mat_key, bones, rigid=False, bias=None, mat_from_index=None):
    uvl = bm.loops.layers.uv.active
    vmap = {}
    for v in bm.verts:
        nv = final.verts.new(v.co)
        vmap[v] = nv
        weights.append(weights_for(v.co, bones, rigid, bias))
    for f in bm.faces:
        try:
            nf = final.faces.new([vmap[v] for v in f.verts])
        except ValueError:
            continue
        if mat_from_index is not None:
            nf.material_index = mat_from_index[f.material_index]
        else:
            nf.material_index = mat_index[mat_key]
        nf.smooth = True
        if uvl:
            for l0, l1 in zip(f.loops, nf.loops):
                l1[uv_final].uv = l0[uvl].uv


for part in PARTS:
    if part[0] == "HELM":
        _, pieces, bones = part
        for bm, key in pieces:
            if key is None:
                append(bm, None, bones, rigid=True,
                       mat_from_index={0: mat_index["steel"], 1: mat_index["dark"]})
            else:
                append(bm, key, bones, rigid=True)
    elif part[0] == "SHRINK":
        _, bm, key, target_bm, offset, bones = part
        tgt_mesh = bpy.data.meshes.new("tgt")
        target_bm.to_mesh(tgt_mesh)
        tgt = bpy.data.objects.new("tgt", tgt_mesh)
        scene.collection.objects.link(tgt)
        src_mesh = bpy.data.meshes.new("src")
        bm.to_mesh(src_mesh)
        src = bpy.data.objects.new("src", src_mesh)
        scene.collection.objects.link(src)
        sw = src.modifiers.new("wrap", "SHRINKWRAP")
        sw.target = tgt
        sw.wrap_method = "PROJECT"
        sw.use_project_y = True
        sw.use_negative_direction = True
        sw.use_positive_direction = True
        sw.wrap_mode = "OUTSIDE_SURFACE"
        sw.offset = offset
        bpy.context.view_layer.objects.active = src
        bpy.ops.object.modifier_apply(modifier="wrap")
        out = bmesh.new()
        out.from_mesh(src.data)
        bpy.data.objects.remove(src)
        bpy.data.objects.remove(tgt)
        append(out, key, bones)
    elif part[0] == "SHIELD":
        _, bm, m = part
        sh_mesh = bpy.data.meshes.new("shield")
        # face the painted side away from his back; the boards and rim are thickened inward
        bm.normal_update()
        if sum((f.normal.y for f in bm.faces)) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(sh_mesh)
        sh = bpy.data.objects.new("shield", sh_mesh)
        scene.collection.objects.link(sh)
        sh.data.materials.append(MATS["linen"][0])     # painted face
        sh.data.materials.append(MATS["wood"][0])      # back boards
        sh.data.materials.append(MATS["leather"][0])   # leather-bound rim
        mod = sh.modifiers.new("solid", "SOLIDIFY")
        mod.thickness = 0.022
        mod.offset = -1.0          # thicken toward his back: the painted face stays outermost
        mod.use_rim = True
        mod.material_offset = 1
        mod.material_offset_rim = 2
        bpy.context.view_layer.objects.active = sh
        bpy.ops.object.modifier_apply(modifier="solid")
        out = bmesh.new()
        out.from_mesh(sh.data)
        bpy.data.objects.remove(sh)
        append(out, None, ["Chest"], rigid=True, mat_from_index={0: mat_index["linen"], 1: mat_index["wood"],
                                                                  2: mat_index["leather"]})
        # the cross on the shield's face: built flat, bent to the same curve, then placed
        cr = orthodox_cross(0.5, 0.0, -0.07, 0.0, thick_ratio=0.11)
        for v in cr.verts:
            x = v.co.x
            v.co.y = 0.75 - math.sqrt(max(0.75 ** 2 - x * x, 0.0)) - 0.0035
        transform(cr, m)
        append(cr, "cross", ["Chest"], rigid=True)
    else:
        bm, key, bones, rigid, smooth, bias = part
        append(bm, key, bones, rigid, bias)

final.to_mesh(mesh)
for i, ws in enumerate(weights):
    for b, w in ws.items():
        groups[b].add([i], w, "REPLACE")

body.parent = rig
mod = body.modifiers.new("Armature", "ARMATURE")
mod.object = rig
bpy.context.view_layer.objects.active = body
bpy.ops.object.shade_smooth()
# keep hard edges crisp (helm rim, plates): auto smooth by angle
try:
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))
except Exception:
    pass

print("CRUSADER verts=%d tris=%d" % (len(mesh.vertices), sum(len(p.vertices) - 2 for p in mesh.polygons)))
OUT.parent.mkdir(parents=True, exist_ok=True)
for ob in scene.objects:
    ob.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_skins=True,
                          export_animations=False, export_apply=False)
print("EXPORTED", OUT)
