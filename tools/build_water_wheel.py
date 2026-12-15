# Builds the water wheel in Blender and exports assets/models/water_wheel.glb.
# Run: blender --background --factory-startup --python tools/build_water_wheel.py
# The "Wheel" object spins around its local X axis; "Supports" stays put.
import math
from pathlib import Path
import bpy, bmesh
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
WOOD = ROOT / "assets/textures/wood"
OUT = ROOT / "assets/models/water_wheel.glb"

RADIUS = 2.6        # outer rim radius (m)
RIM_DEPTH = 0.22    # rim radial thickness
RIM_THICK = 0.12    # rim thickness along the axle
WIDTH = 1.3         # distance between the two rims
PADDLES = 16
SPOKES = 8

bpy.ops.wm.read_factory_settings(use_empty=True)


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

def material(name, tint):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    def tex(file, colorspace):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(WOOD / file))
        t.image.colorspace_settings.name = colorspace
        return t
    alb = nt.nodes.new("ShaderNodeTexImage")
    alb.image = tinted_image(WOOD / "weathered_planks_albedo.png", tint)
    nt.links.new(alb.outputs["Color"], bsdf.inputs["Base Color"])
    rough = tex("weathered_planks_rough.png", "Non-Color")
    nt.links.new(rough.outputs["Color"], bsdf.inputs["Roughness"])
    nrm = tex("weathered_planks_normal.png", "Non-Color")
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(nrm.outputs["Color"], nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return m

WOOD_MAT = material("Wood", (0.8, 0.68, 0.58))
DARK_MAT = material("WoodDark", (0.5, 0.42, 0.36))

def box(name, size, matrix, mat):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob

def cylinder_x(name, radius, length, x, mat, segs=24):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=radius, radius2=radius, depth=length)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"))
    bmesh.ops.translate(bm, verts=bm.verts, vec=(x, 0, 0))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob

def ring(name, r_out, r_in, thick, x, mat, segs=48):
    bm = bmesh.new()
    rings = []
    for (r, dx) in ((r_out, -thick / 2), (r_out, thick / 2), (r_in, thick / 2), (r_in, -thick / 2)):
        rings.append([bm.verts.new((x + dx, r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs))) for i in range(segs)])
    for k in range(4):
        a, b = rings[k], rings[(k + 1) % 4]
        for i in range(segs):
            j = (i + 1) % segs
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob

def rot_x(angle):
    return Matrix.Rotation(angle, 4, "X")

parts = []
for side in (-1, 1):
    x = side * WIDTH / 2
    parts.append(ring(f"Rim{side}", RADIUS, RADIUS - RIM_DEPTH, RIM_THICK, x, WOOD_MAT))
    parts.append(ring(f"InnerRim{side}", RADIUS * 0.62, RADIUS * 0.62 - 0.12, 0.1, x, WOOD_MAT))
    for s in range(SPOKES):
        a = 2 * math.pi * s / SPOKES + (math.pi / SPOKES if side > 0 else 0) * 0
        length = RADIUS - RIM_DEPTH / 2
        m = rot_x(a) @ Matrix.Translation((x, 0, length / 2))
        parts.append(box(f"Spoke{side}_{s}", (0.09, 0.14, length), m, WOOD_MAT))
for p in range(PADDLES):
    a = 2 * math.pi * p / PADDLES
    m = rot_x(a) @ Matrix.Translation((0, 0, RADIUS - 0.32)) @ Matrix.Rotation(math.radians(8), 4, "X")
    parts.append(box(f"Paddle{p}", (WIDTH + RIM_THICK, 0.05, 0.62), m, DARK_MAT))
    # cross braces tying each paddle to the rims
    m2 = rot_x(a + math.pi / PADDLES) @ Matrix.Translation((0, 0, RADIUS - RIM_DEPTH / 2))
    parts.append(box(f"Brace{p}", (WIDTH, 0.06, 0.06), m2, WOOD_MAT))
parts.append(cylinder_x("Hub", 0.32, WIDTH + 0.3, 0, DARK_MAT))

# Join the rotating parts into one object, origin on the axle.
bpy.ops.object.select_all(action="DESELECT")
for p in parts:
    p.select_set(True)
bpy.context.view_layer.objects.active = parts[-1]
bpy.ops.object.join()
wheel = bpy.context.view_layer.objects.active
wheel.name = "Wheel"

# Static: axle, two A-frame posts and a base beam on each side.
statics = [cylinder_x("Axle", 0.12, WIDTH + 1.4, 0, DARK_MAT, segs=16)]
for side in (-1, 1):
    x = side * (WIDTH / 2 + 0.45)
    h = 3.4
    for lean in (-1, 1):
        # A-frame: the two posts meet under the bearing and spread at the base.
        ang = math.radians(16)
        off = lean * (h / 2) * math.sin(ang)
        m = Matrix.Translation((x, off, -h / 2 + 0.1)) @ rot_x(ang * lean)
        statics.append(box(f"Post{side}{lean}", (0.22, 0.22, h), m, DARK_MAT))
    statics.append(box(f"Base{side}", (0.26, 2.4, 0.26), Matrix.Translation((x, 0, -h + 0.1)), DARK_MAT))
    statics.append(box(f"Bearing{side}", (0.3, 0.45, 0.3), Matrix.Translation((x, 0, 0)), DARK_MAT))
bpy.ops.object.select_all(action="DESELECT")
for p in statics:
    p.select_set(True)
bpy.context.view_layer.objects.active = statics[0]
bpy.ops.object.join()
sup = bpy.context.view_layer.objects.active
sup.name = "Supports"

# UVs: cube projection keeps the plank texture at a steady world scale.
for ob in (wheel, sup):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True); bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=1.5)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.shade_flat()

print("WHEEL dims", tuple(round(v, 2) for v in wheel.dimensions), "faces", len(wheel.data.polygons))
print("SUPPORTS dims", tuple(round(v, 2) for v in sup.dimensions))
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_apply=True)
print("EXPORTED", OUT, OUT.stat().st_size)
