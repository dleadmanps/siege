# Turns the Poly Haven rock scans (tools/fetch_rocks.py) into game rocks:
#   - assets/models/rocks/<name>.glb with <name>_LOD0.._LOD2 meshes (Blender decimate of the scan),
#   - <name>_normal.png: the full-resolution scan (with its own normal map) baked onto LOD0's UVs, so
#     the decimated silhouettes still shade like the 100k+ triangle original,
#   - <name>_albedo.jpg / <name>_arm.jpg copied from the scan (AO, roughness, metal).
# Plus two roughly round ammunition stones (stone_a, stone_b): scans pulled towards a sphere and scaled
# to the volume of a unit-diameter ball, so the game scales them by 2r for a stone of radius r.
# Run: blender --background --factory-startup --python tools/build_rocks.py [-- name ...]
import math, shutil, sys
from pathlib import Path
import bpy, bmesh

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "tools/_rocks_raw"
OUT = ROOT / "assets/models/rocks"
OUT.mkdir(parents=True, exist_ok=True)

# name: (scan, max horizontal size in m at scale 1, triangle budgets per LOD, sphere-cast factor or 0)
ROCKS = {
    "boulder_jagged": ("boulder_01", 3.0, [6000, 1600, 420], 0.0),
    "boulder_block": ("namaqualand_boulder_03", 3.0, [5000, 1400, 380], 0.0),
    "boulder_round": ("namaqualand_boulder_04", 3.0, [5000, 1400, 380], 0.0),
    "river_rock": ("namaqualand_boulder_06", 2.4, [4500, 1200, 340], 0.0),
    "rock_slab": ("rock_07", 2.6, [3000, 900, 260], 0.0),
    "stone_a": ("namaqualand_boulder_04", 0.0, [2400], 0.55),
    "stone_b": ("namaqualand_boulder_06", 0.0, [2400], 0.6),
}
BURY = 0.18          # this fraction of the rock's height sits below its origin (into the ground)
BAKE = 2048

only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def gpu():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = kind
                prefs.get_devices()
                if any(d.type == kind for d in prefs.devices):
                    for d in prefs.devices:
                        d.use = d.type == kind
                    sc.cycles.device = "GPU"
                    print("bake on", kind)
                    break
            except TypeError:
                pass
    except Exception as e:
        print("CPU bake:", e)
    sc.cycles.samples = 8


def import_settings(path, normal=False):
    """VRAM-compressed with mipmaps (a headless import can't detect 3D use); normal maps as BC5/RGTC."""
    imp = Path(str(path) + ".import")
    if imp.exists() and "compress/mode=2" in imp.read_text():
        return
    imp.write_text('[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n\n[params]\n\n'
                   'compress/mode=2\ncompress/normal_map=%d\nmipmaps/generate=true\ndetect_3d/compress_to=0\n'
                   % (1 if normal else 2))


def tri_count(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def build(name, spec):
    scan, size, budgets, cast = spec
    bpy.ops.wm.read_factory_settings(use_empty=True)
    gpu()
    bpy.ops.import_scene.gltf(filepath=str(RAW / scan / f"{scan}.gltf"), merge_vertices=True)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    hi = bpy.context.view_layer.objects.active
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    hi.name = name + "_high"
    # Weld the vertices the glTF split along UV seams (some scans only weld within a tolerance) and drop
    # the custom normals, or the collapse decimator stops at every seam.
    bm = bmesh.new()
    bm.from_mesh(hi.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=max(hi.dimensions) * 2e-4)
    bm.to_mesh(hi.data)
    bm.free()
    if hi.data.has_custom_normals:
        bpy.ops.mesh.customdata_custom_splitnormals_clear()

    if cast > 0.0:
        # Ammunition: pull the scan towards a ball (a dressed stone), keep its surface character.
        bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
        m = hi.modifiers.new("cast", "CAST")
        m.cast_type = "SPHERE"
        m.factor = cast
        bpy.ops.object.modifier_apply(modifier="cast")

    # Scale and place the origin.
    bm = bmesh.new()
    bm.from_mesh(hi.data)
    vol = abs(bm.calc_volume())
    bm.free()
    d = hi.dimensions
    if size > 0.0:
        k = size / max(d.x, d.y)
    else:
        k = (math.pi / 6.0 / vol) ** (1.0 / 3.0)   # volume of a sphere of diameter 1
        print("%s: volume/bbox %.2f" % (name, vol / (d.x * d.y * d.z)))
    me = hi.data
    xs = [v.co for v in me.vertices]
    lo = [min(c[i] for c in xs) for i in range(3)]
    hi_ = [max(c[i] for c in xs) for i in range(3)]
    cx, cy = (lo[0] + hi_[0]) / 2, (lo[1] + hi_[1]) / 2
    if size > 0.0:
        cz = lo[2] + BURY * (hi_[2] - lo[2])
    else:
        cz = (lo[2] + hi_[2]) / 2                  # stones: centred, like the sphere they replace
    for v in me.vertices:
        v.co.x = (v.co.x - cx) * k
        v.co.y = (v.co.y - cy) * k
        v.co.z = (v.co.z - cz) * k
    me.update()
    bpy.context.view_layer.update()
    print("%s: %d tris, %.2f x %.2f x %.2f m" % (name, tri_count(hi), *hi.dimensions))

    # LODs by collapse decimation (UVs kept, so the scan's maps still fit).
    lods = []
    for i, budget in enumerate(budgets):
        ob = hi.copy()
        ob.data = hi.data.copy()
        ob.name = "%s_LOD%d" % (name, i)
        ob.data.name = ob.name
        bpy.context.collection.objects.link(ob)
        dm = ob.modifiers.new("dec", "DECIMATE")
        dm.ratio = min(1.0, budget / tri_count(hi))
        dm.use_collapse_triangulate = True
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier="dec")
        bpy.ops.object.shade_smooth()
        print("  LOD%d %d tris" % (i, tri_count(ob)))
        lods.append(ob)

    # Bake the scan (geometry + its normal map) onto LOD0.
    low = lods[0]
    img = bpy.data.images.new(name + "_normal", BAKE, BAKE, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    mat = bpy.data.materials.new(name + "_bake")
    mat.use_nodes = True
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    mat.node_tree.nodes.active = tex
    low.data.materials.clear()
    low.data.materials.append(mat)
    bpy.ops.object.select_all(action="DESELECT")
    hi.select_set(True)
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    ext = max(low.dimensions) * 0.03
    bpy.ops.object.bake(type="NORMAL", use_selected_to_active=True, cage_extrusion=ext,
                        max_ray_distance=ext * 2.5, margin=12, normal_space="TANGENT")
    img.filepath_raw = str(OUT / f"{name}_normal.png")
    img.file_format = "PNG"
    img.save()
    low.data.materials.clear()

    import_settings(OUT / f"{name}_normal.png", normal=True)
    # Scan colour and AO/roughness/metal maps (stones use their boulder's: see make_rock_scenes.gd).
    if cast == 0.0:
        for src, dst in (("diff", "albedo"), ("arm", "arm")):
            f = RAW / scan / "textures" / f"{scan}_{src}_2k.jpg"
            shutil.copyfile(f, OUT / f"{name}_{dst}.jpg")
            import_settings(OUT / f"{name}_{dst}.jpg")

    bpy.ops.object.select_all(action="DESELECT")
    for ob in lods:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = lods[0]
    bpy.ops.export_scene.gltf(filepath=str(OUT / f"{name}.glb"), export_format="GLB", use_selection=True,
                              export_materials="NONE", export_tangents=True, export_normals=True,
                              export_apply=True)
    print("EXPORTED", name)


for name, spec in ROCKS.items():
    if not only or name in only:
        build(name, spec)
