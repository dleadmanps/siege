"""Stage 6: the sculpt, made into the game's soldier.

Each sculpted piece (assets_src/crusader/wip.blend) gets a low-poly copy (decimated to a game
budget; mail always hidden under the armour removed), UV-unwrapped into one of five texture
sets, and baked from the sculpt in Cycles: tangent normals (folds, dents, rivets, lames, plus
the mail rings and linen weave of the materials), ambient occlusion, colour (the red crosses come
from the sewn-on patches) and roughness. The lows are skinned to the humanoid rig that
world/soldier.gd animates and exported as assets/models/camp/soldier.glb.

    blender -b --factory-startup --python tools/crusader/s6_game.py [-- --res 2048]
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
from joints import J  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assets_src/crusader/wip.blend"
OUT = ROOT / "assets/models/camp/soldier.glb"
BAKED = ROOT / "assets_src/crusader/baked"
TEX = ROOT / "assets/textures"
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
RES = int(argv[argv.index("--res") + 1]) if "--res" in argv else 2048
BAKED.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=str(SRC))
scene = bpy.context.scene
for o in scene.objects:
    o.select_set(False)
H = {o.name: o for o in scene.objects if o.type == "MESH"}

# ---------------------------------------------------------------- texture sets and pieces
# piece: (texture set, target triangles, bones, rigid, extra bake sources)
SETS = {"mail": (RES, 0.8), "linen": (RES, 0.0), "steel": (RES, 1.0), "leather": (RES // 2, 0.0),
        "shield": (RES // 2, 0.0), "skin": (RES // 2, 0.0)}
PIECES = {
    "Mail": ("mail", 9000, None, False, []),
    "Surcoat": ("linen", 9000, ["Hips", "Spine", "Chest", "Thigh.L", "Thigh.R"], False, ["CrossPatch"]),
    "Belt": ("leather", 700, ["Hips", "Spine"], False, []),
    "Buckle": ("steel", 160, ["Hips"], True, []),
    "Helm": ("steel", 2600, ["Head"], True, []),
    "Spear.Shaft": ("leather", 500, ["Hand.R"], True, []),
    "Spear.Head": ("steel", 300, ["Hand.R"], True, []),
    "Sword.Scabbard": ("leather", 500, ["Hips"], True, []),
    "Sword.Chape": ("steel", 90, ["Hips"], True, []),
    "Sword.Hilt": ("steel", 400, ["Hips"], True, []),
    "Shield": ("shield", 1400, ["Chest"], True, ["Shield.Cross"]),
    "Shield.Guige": ("leather", 300, ["Chest"], True, []),
    # the man himself shows only at his face (through the sights) and his gloved hands
    "Man": ("skin", 3200, None, False, []),
    "Eye.L": ("skin", 160, ["Head"], True, []),
    "Eye.R": ("skin", 160, ["Head"], True, []),
}
for s, X in (("L", 1), ("R", -1)):
    PIECES.update({
        f"Plate.Greave.{s}": ("steel", 1100, [f"Shin.{s}"], True, []),
        f"Strap.Greave21.{s}": ("leather", 120, [f"Shin.{s}"], True, []),
        f"Strap.Greave41.{s}": ("leather", 120, [f"Shin.{s}"], True, []),
        f"Plate.Knee.{s}": ("steel", 600, [f"Thigh.{s}", f"Shin.{s}"], False, []),
        f"Plate.Sabaton.{s}": ("steel", 1000, [f"Foot.{s}", f"Shin.{s}"], False, []),
        f"Plate.Spaulder.{s}": ("steel", 1500, ["Chest", f"UpperArm.{s}"], False, []),
        f"Plate.Cuff.{s}": ("steel", 700, [f"ForeArm.{s}"], True, []),
    })

# ---------------------------------------------------------------- high-poly materials for baking
# The sculpts have no UVs: their materials project the tiling textures in object space (box
# projection), with the albedo's light/dark as surface relief. Emission carries the albedo so an
# EMIT bake gives clean colour even for metals.
_imgs = {}


def img(rel, data=False):
    if rel not in _imgs:
        im = bpy.data.images.load(str(TEX / rel))
        if data:
            im.colorspace_settings.name = "Non-Color"
        _imgs[rel] = im
    return _imgs[rel]


def hi_mat(name, albedo, tile, rough=None, rough_value=0.8, bump=0.6, tint=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / tile, 1 / tile, 1 / tile)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img(albedo)
    t.projection = "BOX"
    t.projection_blend = 0.25
    nt.links.new(mp.outputs["Vector"], t.inputs["Vector"])
    col = t.outputs["Color"]
    if tint:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(col, mix.inputs[6])
        mix.inputs[7].default_value = tint
        col = mix.outputs[2]
    nt.links.new(col, bsdf.inputs["Base Color"])
    nt.links.new(col, bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 1.0
    if rough:
        r = nt.nodes.new("ShaderNodeTexImage")
        r.image = img(rough, data=True)
        r.projection = "BOX"
        r.projection_blend = 0.25
        nt.links.new(mp.outputs["Vector"], r.inputs["Vector"])
        nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = rough_value
    if bump:
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(t.outputs["Color"], bw.inputs["Color"])
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = 0.002
        nt.links.new(bw.outputs["Val"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return m


HM = {
    "mail": hi_mat("hi_mail", "armour/mail_albedo.png", 0.16, "armour/mail_rough.png", bump=1.0),
    "linen": hi_mat("hi_linen", "armour/linen_white_albedo.png", 0.45, rough_value=0.95, bump=0.25),
    "cross": hi_mat("hi_cross", "armour/linen_red_albedo.png", 0.45, rough_value=0.92, bump=0.25),
    "steel": hi_mat("hi_steel", "armour/steel_grey_albedo.png", 0.55, "armour/steel_rough.png", bump=0.3),
    "lining": hi_mat("hi_lining", "armour/leather_albedo.png", 0.35, rough_value=1.0, bump=0.0, tint=(0.05, 0.045, 0.04, 1)),
    "leather": hi_mat("hi_leather", "armour/leather_albedo.png", 0.35, "armour/leather_rough.png", bump=0.4),
    "belt": hi_mat("hi_belt", "armour/leather_red_albedo.png", 0.35, "armour/leather_rough.png", bump=0.4),
    "wood": hi_mat("hi_wood", "wood/weathered_planks_albedo.png", 1.2, rough_value=0.85, bump=0.5),
    "skin": hi_mat("hi_skin", "armour/linen_white_albedo.png", 0.45, rough_value=0.55, bump=0.05,
                   tint=(0.72, 0.52, 0.42, 1)),
    "eyewhite": hi_mat("hi_eyewhite", "armour/linen_white_albedo.png", 0.45, rough_value=0.25, bump=0.0,
                       tint=(0.86, 0.83, 0.78, 1)),
    "iris": hi_mat("hi_iris", "armour/linen_white_albedo.png", 0.45, rough_value=0.2, bump=0.0,
                   tint=(0.16, 0.11, 0.07, 1)),
    "shaft": hi_mat("hi_shaft", "wood/weathered_planks_albedo.png", 0.6, rough_value=0.7, bump=0.3,
                    tint=(0.85, 0.7, 0.55, 1)),
}
HIGH_MAT = {"Mail": ["mail"], "Surcoat": ["linen"], "CrossPatch": ["cross"], "Belt": ["belt"], "Buckle": ["steel"],
            "Helm": ["steel", "lining"], "Spear.Shaft": ["shaft"], "Spear.Head": ["steel"],
            "Sword.Scabbard": ["leather"], "Sword.Chape": ["steel"], "Sword.Hilt": ["steel"],
            "Shield": ["linen", "wood", "leather"], "Shield.Cross": ["cross"], "Shield.Guige": ["leather"],
            "Man": ["skin", "leather"], "Eye.L": ["eyewhite", "iris"], "Eye.R": ["eyewhite", "iris"]}
for name, ob in H.items():
    keys = HIGH_MAT.get(name, ["leather"] if name.startswith("Strap") else ["steel"])
    ob.data.materials.clear()
    for k in keys:
        ob.data.materials.append(HM[k])
    if len(keys) == 1:
        ob.data.polygons.foreach_set("material_index", np.zeros(len(ob.data.polygons), dtype=np.int32))

# ---------------------------------------------------------------- low-poly copies
def bvh_of(obs):
    bm = bmesh.new()
    for o in obs:
        tmp = o.data.copy()
        tmp.transform(o.matrix_world)
        bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
    return BVHTree.FromBMesh(bm)


cover = bvh_of([o for n, o in H.items() if n not in ("Mail", "Man", "Eye.L", "Eye.R", "CrossPatch", "Shield.Cross")])
LOW = {}
for name, (tset, tris, *_rest) in PIECES.items():
    hi = H[name]
    me = hi.data.copy()
    lo = bpy.data.objects.new(name + "_low", me)
    scene.collection.objects.link(lo)
    lo.matrix_world = hi.matrix_world
    if name == "Mail":
        # drop the mail that is always covered: the torso and shoulders under surcoat and spaulders,
        # the neck under the helm, the shins and feet under greaves and sabatons
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        gone = []
        for f in bm.faces:
            c = f.calc_center_median()
            if 0.47 < c.z < 0.95:
                continue                    # thighs: the skirt swings open as he walks
            hit = cover.ray_cast(c + f.normal * 0.002, f.normal, 0.06)
            if hit[0] is not None:
                gone.append(f)
        bmesh.ops.delete(bm, geom=gone, context="FACES")
        bm.to_mesh(me)
        bm.free()
    if name == "Man":
        # only his face behind the sights and his gloved hands are ever seen
        bm = bmesh.new()
        bm.from_mesh(me)
        ez = J["eye.L"].z
        gone = [f for f in bm.faces if f.material_index != 1 and not (
            f.calc_center_median().y < -0.04 and abs(f.calc_center_median().x) < 0.075
            and ez - 0.06 < f.calc_center_median().z < ez + 0.035)]
        bmesh.ops.delete(bm, geom=gone, context="FACES")
        bm.to_mesh(me)
        bm.free()
    ratio = min(1.0, tris / max(1, sum(len(p.vertices) - 2 for p in me.polygons)))
    dec = lo.modifiers.new("dec", "DECIMATE")
    dec.ratio = ratio
    dec.use_collapse_triangulate = True
    bpy.context.view_layer.objects.active = lo
    lo.select_set(True)
    bpy.ops.object.modifier_apply(modifier="dec")
    lo.select_set(False)
    lo.data.materials.clear()
    LOW[name] = lo
    print("LOW", name, sum(len(p.vertices) - 2 for p in lo.data.polygons))

# ---------------------------------------------------------------- UVs per texture set
for tset in SETS:
    obs = [LOW[n] for n, p in PIECES.items() if p[0] == tset]
    for o in scene.objects:
        o.select_set(o in obs)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=0.005, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")
for o in scene.objects:
    o.select_set(False)

# ---------------------------------------------------------------- bake
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 1
bk = scene.render.bake
bk.use_selected_to_active = True
bk.cage_extrusion = 0.012
bk.max_ray_distance = 0.03
bk.margin = 4
bk.use_clear = False
LOW_MAT = {}
IMAGES = {}
for tset, (res, metal) in SETS.items():
    ims = {}
    for kind in ("albedo", "normal", "rough", "ao"):
        im = bpy.data.images.new(f"crusader_{tset}_{kind}", res, res, alpha=False, float_buffer=False)
        im.generated_color = (0.5, 0.5, 1.0, 1.0) if kind == "normal" else (0.5, 0.5, 0.5, 1.0)
        if kind != "albedo":
            im.colorspace_settings.name = "Non-Color"
        ims[kind] = im
    IMAGES[tset] = ims
    mat = bpy.data.materials.new(f"Crusader_{tset}")
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    mat.node_tree.nodes.active = node
    LOW_MAT[tset] = (mat, node)
    for n, p in PIECES.items():
        if p[0] == tset:
            LOW[n].data.materials.append(mat)

passes = [("albedo", "EMIT", 1), ("normal", "NORMAL", 1), ("rough", "ROUGHNESS", 1), ("ao", "AO", 24)]
for kind, btype, samples in passes:
    scene.cycles.samples = samples
    for n, p in PIECES.items():
        tset = p[0]
        mat, node = LOW_MAT[tset]
        node.image = IMAGES[tset][kind]
        lo = LOW[n]
        srcs = [H[n]] + [H[e] for e in p[4]]
        for o in scene.objects:
            o.select_set(o in srcs or o is lo)
        bpy.context.view_layer.objects.active = lo
        try:
            bpy.ops.object.bake(type=btype, normal_space="TANGENT")
        except RuntimeError as e:
            print("BAKE FAIL", n, kind, e)
    print("BAKED", kind)

# ORM: occlusion, roughness, metal
for tset, (res, metal) in SETS.items():
    ims = IMAGES[tset]
    ao = np.array(ims["ao"].pixels[:]).reshape(-1, 4)
    ro = np.array(ims["rough"].pixels[:]).reshape(-1, 4)
    orm = np.ones_like(ao)
    orm[:, 0] = ao[:, 0]
    orm[:, 1] = ro[:, 0]
    orm[:, 2] = metal
    im = bpy.data.images.new(f"crusader_{tset}_orm", res, res, alpha=False)
    im.colorspace_settings.name = "Non-Color"
    im.pixels[:] = orm.ravel()
    ims["orm"] = im
    for kind in ("albedo", "normal", "orm"):
        ims[kind].filepath_raw = str(BAKED / f"crusader_{tset}_{kind}.png")
        ims[kind].file_format = "PNG"
        ims[kind].save()

# ---------------------------------------------------------------- game materials
gltf_group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
gltf_group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
for tset, (mat, _node) in LOW_MAT.items():
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    ims = IMAGES[tset]
    a = nt.nodes.new("ShaderNodeTexImage")
    a.image = ims["albedo"]
    nt.links.new(a.outputs["Color"], bsdf.inputs["Base Color"])
    nm = nt.nodes.new("ShaderNodeTexImage")
    nm.image = ims["normal"]
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(nm.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    o = nt.nodes.new("ShaderNodeTexImage")
    o.image = ims["orm"]
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(o.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    g = nt.nodes.new("ShaderNodeGroup")
    g.node_tree = gltf_group
    nt.links.new(sep.outputs["Red"], g.inputs["Occlusion"])

# ---------------------------------------------------------------- rig and skin
# the rig follows the man's own skeleton (joints.json, measured on the posed base body)
def _j(k, x0=False):
    v = J[k]
    return (0.0 if x0 else v.x, v.y, v.z)


BONES = {
    "Hips": (_j("pelvis", True), _j("spine", True), None),
    "Spine": (_j("spine", True), _j("chest", True), "Hips"),
    "Chest": (_j("chest", True), _j("neck", True), "Spine"),
    "Neck": (_j("neck", True), _j("head", True), "Chest"),
    "Head": (_j("head", True), _j("head_top", True), "Neck"),
}
for s in ("L", "R"):
    BONES.update({
        f"UpperArm.{s}": (_j(f"shoulder.{s}"), _j(f"elbow.{s}"), "Chest"),
        f"ForeArm.{s}": (_j(f"elbow.{s}"), _j(f"wrist.{s}"), f"UpperArm.{s}"),
        f"Hand.{s}": (_j(f"wrist.{s}"), _j(f"hand_tip.{s}"), f"ForeArm.{s}"),
        f"Thigh.{s}": (_j(f"hip.{s}"), _j(f"knee.{s}"), "Hips"),
        f"Shin.{s}": (_j(f"knee.{s}"), _j(f"ankle.{s}"), f"Thigh.{s}"),
        f"Foot.{s}": (_j(f"ankle.{s}"), _j(f"toe.{s}"), f"Shin.{s}"),
    })
arm_data = bpy.data.armatures.new("CrusaderRig")
rig = bpy.data.objects.new("Crusader", arm_data)
scene.collection.objects.link(rig)
for o in scene.objects:
    o.select_set(False)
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

SEG = {n: (np.array(h, float), np.array(t, float)) for n, (h, t, _) in BONES.items()}


def seg_dist(P, a, b):
    ab = b - a
    t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


def skin(lo, bones, rigid):
    me = lo.data
    P = np.array([lo.matrix_world @ v.co for v in me.vertices])
    names = bones or list(BONES)
    if rigid or len(names) == 1:
        W = np.zeros((len(P), len(names)))
        W[:, 0] = 1.0
    else:
        D = np.stack([np.maximum(seg_dist(P, *SEG[b]), 0.01) for b in names], axis=1)
        if bones is None:
            # the whole body: keep the legs off each other and off the arms
            for j, b in enumerate(names):
                if b.endswith(".L"):
                    D[P[:, 0] < -0.02, j] *= 50
                if b.endswith(".R"):
                    D[P[:, 0] > 0.02, j] *= 50
        W = 1.0 / D ** 6
        W /= W.sum(axis=1, keepdims=True)
        # smooth over the mesh a little (soft joints)
        e = np.empty(len(me.edges) * 2, dtype=np.int64)
        me.edges.foreach_get("vertices", e)
        e = e.reshape(-1, 2)
        deg = np.bincount(e.ravel(), minlength=len(P))[:, None].clip(1)
        for _ in range(3):
            acc = np.zeros_like(W)
            np.add.at(acc, e[:, 0], W[e[:, 1]])
            np.add.at(acc, e[:, 1], W[e[:, 0]])
            W = 0.5 * W + 0.5 * acc / deg
        W[W < 0.02] = 0
        W /= W.sum(axis=1, keepdims=True)
    for j, b in enumerate(names):
        vg = lo.vertex_groups.get(b) or lo.vertex_groups.new(name=b)
        for i in np.nonzero(W[:, j])[0]:
            vg.add([int(i)], float(W[i, j]), "REPLACE")


for n, p in PIECES.items():
    skin(LOW[n], p[2], p[3])

# one skinned mesh
lows = list(LOW.values())
for o in scene.objects:
    o.select_set(o in lows)
bpy.context.view_layer.objects.active = LOW["Mail"]
bpy.ops.object.join()
body = LOW["Mail"]
body.name = "CrusaderMesh"
body.data.name = "CrusaderMesh"
for b in BONES:
    if b not in body.vertex_groups:
        body.vertex_groups.new(name=b)
body.parent = rig
mod = body.modifiers.new("Armature", "ARMATURE")
mod.object = rig
for p in body.data.polygons:
    p.use_smooth = True
tris = sum(len(p.vertices) - 2 for p in body.data.polygons)
print("CRUSADER tris", tris, "verts", len(body.data.vertices), "materials", len(body.data.materials))

# export only the rig and the game mesh
for o in list(scene.objects):
    o.select_set(o in (rig, body))
bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_skins=True,
                          export_animations=False, export_apply=False)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "assets_src/crusader/game.blend"))
print("EXPORTED", OUT)
