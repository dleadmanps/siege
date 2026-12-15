extends SceneTree
## Turns assets/models/spruce_real.glb into the scene Terrain3D instances (one MeshInstance3D per
## LOD, named _LOD0.._LOD3, with the game's materials) and points the terrain's tree asset at it.
## Run after tools/build_spruce.py and tools/finish_spruce_textures.py:
##   godot --headless --path . --import
##   godot --headless --path . --script res://tools/make_spruce_scene.gd

const GLB := "res://assets/models/spruce_real.glb"
const OUT := "res://assets/models/spruce_real.tscn"
const MAT_DIR := "res://assets/materials"
const TEX := "res://assets/textures/spruce/"
# LOD switch distances (m). LOD3 is the flat impostor.
const RANGES := [30.0, 110.0, 320.0, 1200.0]


func _initialize() -> void:
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(MAT_DIR))
	var mats := {
		"Needles": _foliage(TEX + "spruce_atlas_albedo.png", TEX + "spruce_atlas_normal.png", "spruce_needles"),
		"Impostor": _foliage(TEX + "spruce_impostor_albedo.png", "", "spruce_impostor"),
		"Bark": _bark(),
	}
	var src: Node = (load(GLB) as PackedScene).instantiate()
	var root := Node3D.new()
	root.name = "SpruceReal"
	var lods := {}
	for mi in src.find_children("*", "MeshInstance3D", true, false):
		var n: String = mi.name
		var i := n.find("LOD")
		if i >= 0:
			lods[int(n.substr(i + 3, 1))] = mi
	for lod in range(lods.size()):
		var mi: MeshInstance3D = lods[lod]
		var out := MeshInstance3D.new()
		out.name = "MeshInstance3D_LOD%d" % lod
		out.mesh = mi.mesh
		out.visible = lod == 0
		for s in mi.mesh.get_surface_count():
			var m: Material = mi.mesh.surface_get_material(s)
			var key := m.resource_name if m else ""
			if mats.has(key):
				out.set_surface_override_material(s, mats[key])
			else:
				push_warning("No material for surface %d (%s) of LOD%d" % [s, key, lod])
		root.add_child(out)
		out.owner = root
		print("LOD%d: %d surfaces, %d vertices" % [lod, mi.mesh.get_surface_count(), _verts(mi.mesh)])
	var ps := PackedScene.new()
	ps.pack(root)
	ResourceSaver.save(ps, OUT)
	print("SAVED ", OUT)
	src.free()
	root.free()

	var assets: Terrain3DAssets = load("res://world/terrain_assets.tres")
	var tree: Terrain3DMeshAsset = assets.get_mesh_asset(0)
	tree.scene_file = load(OUT)
	tree.lod0_range = RANGES[0]
	tree.lod1_range = RANGES[1]
	tree.lod2_range = RANGES[2]
	tree.lod3_range = RANGES[3]
	tree.last_lod = 3
	tree.last_shadow_lod = 2     # the flat impostors cast no shadows
	ResourceSaver.save(assets, "res://world/terrain_assets.tres")
	print("TREE ASSET lods=%d ranges=%s" % [tree.lod_count, RANGES])
	quit()


func _foliage(albedo: String, normal: String, name: String) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = load("res://world/foliage.gdshader")
	m.set_shader_parameter("albedo_tex", load(albedo))
	if normal != "":
		m.set_shader_parameter("normal_tex", load(normal))
	else:
		m.set_shader_parameter("use_normal_map", false)
		m.set_shader_parameter("flutter", 0.0)
		# The flat picture is lit as one surface; tone it to match the real cards beside it.
		m.set_shader_parameter("brightness", 0.78)
		m.set_shader_parameter("saturation", 0.85)
		m.set_shader_parameter("view_normal", 0.75)
	ResourceSaver.save(m, "%s/%s.tres" % [MAT_DIR, name])
	return load("%s/%s.tres" % [MAT_DIR, name])


func _bark() -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_texture = load("res://assets/textures/wood/pine_bark_albedo.png")
	m.albedo_color = Color(0.62, 0.55, 0.5)       # spruce bark: greyer and darker than pine
	m.normal_enabled = true
	m.normal_texture = load("res://assets/textures/wood/pine_bark_normal.png")
	m.roughness_texture = load("res://assets/textures/wood/pine_bark_rough.png")
	m.vertex_color_use_as_albedo = true             # vertex colour carries the crown's shade
	ResourceSaver.save(m, MAT_DIR + "/spruce_bark.tres")
	return load(MAT_DIR + "/spruce_bark.tres")


func _verts(mesh: Mesh) -> int:
	var n := 0
	for s in mesh.get_surface_count():
		n += (mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	return n
