# Builds a spruce in Blender; exports assets/models/spruce.glb. (Rocks: see tools/build_rocks.py.)
# Run: blender --background --factory-startup --python tools/build_nature.py
import math, random
from pathlib import Path
import bpy, bmesh
from mathutils import Vector, noise

ROOT = Path(__file__).resolve().parent.parent
TEX = ROOT / "assets/textures"
random.seed(7)

def flat_material(name, color, rough=0.9):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough
    return m

def textured_material(name, albedo, tint=(1, 1, 1)):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    t = nt.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(str(albedo))
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0; mix.inputs[7].default_value = (*tint, 1)
    nt.links.new(t.outputs["Color"], mix.inputs[6]); nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.95
    return m

def export(obj, path):
    bpy.ops.object.select_all(action="DESELECT"); obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True)
    print("EXPORTED", path.name, tuple(round(v, 2) for v in obj.dimensions), len(obj.data.polygons))

def new_object(name, bm, mats):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for m in mats: me.materials.append(m)
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob

# ---------------------------------------------------------------- spruce
bpy.ops.wm.read_factory_settings(use_empty=True)
bark = flat_material("Bark", (0.16, 0.10, 0.07))
needles = flat_material("Needles", (0.045, 0.11, 0.055))
bm = bmesh.new()
H = 14.0
geom = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=0.38, radius2=0.08, depth=H)
for v in geom["verts"]:
    v.co.z += H / 2
for f in bm.faces:
    f.material_index = 0
TIERS = 8
for i in range(TIERS):
    t = i / (TIERS - 1)
    base = 2.2 + t * (H - 3.6)
    r = 3.1 * (1 - t) ** 0.9 + 0.55
    height = 3.4 - 1.4 * t
    segs = 11
    g = bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r, radius2=0.05, depth=height)
    rot = random.random() * math.pi
    for v in g["verts"]:
        x, y = v.co.x, v.co.y
        v.co.x = x * math.cos(rot) - y * math.sin(rot)
        v.co.y = x * math.sin(rot) + y * math.cos(rot)
        v.co.z += base + height / 2
        if v.co.z < base + 0.01:  # jagged, drooping rim
            k = 0.75 + 0.5 * random.random()
            v.co.x *= k; v.co.y *= k; v.co.z -= 0.35 * random.random() + 0.25
    for f in g["faces"] if "faces" in g else []:
        f.material_index = 1
# create_cone doesn't return faces: mark foliage faces by height of their centre.
for f in bm.faces:
    c = f.calc_center_median()
    f.material_index = 1 if (Vector((c.x, c.y, 0)).length > 0.5 or c.z > H - 0.3) else 0
spruce = new_object("Spruce", bm, [bark, needles])
bpy.ops.object.select_all(action="DESELECT"); spruce.select_set(True)
bpy.context.view_layer.objects.active = spruce; bpy.ops.object.shade_flat()
export(spruce, ROOT / "assets/models/spruce.glb")

# ---------------------------------------------------------------- boulder
# Retired: the scattered rocks are photoscans now (tools/fetch_rocks.py, tools/build_rocks.py,
# tools/make_rock_scenes.gd -> assets/models/rocks/). The old assets/models/boulder.glb is left on disk
# only because world/surface_relief.gd still preloads it.
