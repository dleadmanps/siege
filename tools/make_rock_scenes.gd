extends SceneTree
## Turns the rock GLBs from tools/build_rocks.py into what the game uses:
##   - assets/models/rocks/<rock>.tscn: Terrain3D instancer scenes (MeshInstance3D_LOD0..2, rock shader)
##   - assets/models/rocks/stone_a_mesh.tres, stone_b_mesh.tres: unit-diameter ammunition stones with a
##     StandardMaterial3D (scaled by 2r in the trebuchet and the camp piles).
## Run after build_rocks.py:
##   godot --headless --path . --import
##   godot --headless --path . --script res://tools/make_rock_scenes.gd

const DIR := "res://assets/models/rocks/"
# rock: [tint, saturation, brightness, wet_darken]
const ROCKS := {
	"boulder_jagged": [Color(1.0, 0.99, 0.97), 0.6, 0.9, 0.5],
	"boulder_block": [Color(1.0, 0.99, 0.97), 0.55, 0.88, 0.5],
	"boulder_round": [Color(1.0, 0.99, 0.97), 0.55, 0.88, 0.5],
	"river_rock": [Color(0.98, 0.98, 0.97), 0.55, 0.82, 0.55],
	"rock_slab": [Color(1.0, 0.99, 0.97), 0.6, 0.92, 0.55],
}
const STONES := {
	"stone_a": "boulder_round",
	"stone_b": "river_rock",
}


func _initialize() -> void:
	for rock in ROCKS:
		_rock_scene(rock, ROCKS[rock])
	for stone in STONES:
		_stone_mesh(stone, STONES[stone])
	quit()


func _lods(name: String) -> Dictionary:
	var src: Node = (load(DIR + name + ".glb") as PackedScene).instantiate()
	var lods := {}
	for mi in src.find_children("*", "MeshInstance3D", true, false):
		var i: int = mi.name.find("LOD")
		if i >= 0:
			lods[int(mi.name.substr(i + 3, 1))] = (mi as MeshInstance3D).mesh
	src.free()
	return lods


func _rock_scene(name: String, look: Array) -> void:
	var m := ShaderMaterial.new()
	m.shader = load(DIR + "rock.gdshader")
	m.set_shader_parameter("albedo_tex", load(DIR + name + "_albedo.jpg"))
	m.set_shader_parameter("normal_tex", load(DIR + name + "_normal.png"))
	m.set_shader_parameter("arm_tex", load(DIR + name + "_arm.jpg"))
	m.set_shader_parameter("tint", look[0])
	m.set_shader_parameter("saturation", look[1])
	m.set_shader_parameter("brightness", look[2])
	m.set_shader_parameter("wet_darken", look[3])
	ResourceSaver.save(m, DIR + name + "_mat.tres")
	m = load(DIR + name + "_mat.tres")

	var lods := _lods(name)
	var root := Node3D.new()
	root.name = name.to_pascal_case()
	for lod in range(lods.size()):
		var out := MeshInstance3D.new()
		out.name = "MeshInstance3D_LOD%d" % lod
		out.mesh = lods[lod]
		out.material_override = m
		out.visible = lod == 0
		root.add_child(out)
		out.owner = root
	var ps := PackedScene.new()
	ps.pack(root)
	ResourceSaver.save(ps, DIR + name + ".tscn")
	root.free()
	print("SAVED %s.tscn (%d LODs)" % [name, lods.size()])


func _stone_mesh(name: String, tex: String) -> void:
	var m := StandardMaterial3D.new()
	m.resource_name = name
	m.albedo_texture = load(DIR + tex + "_albedo.jpg")
	m.albedo_color = Color(0.74, 0.8, 0.98)   # cancels the scan's ochre: grey granite
	m.normal_enabled = true
	m.normal_texture = load(DIR + name + "_normal.png")
	m.normal_scale = 1.1
	m.orm_texture = load(DIR + tex + "_arm.jpg")   # Poly Haven ARM = Godot ORM (AO, rough, metal)
	m.ao_enabled = true
	m.ao_light_affect = 0.3
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	ResourceSaver.save(m, DIR + name + "_mat.tres")
	var mesh: ArrayMesh = (_lods(name)[0] as ArrayMesh).duplicate()
	mesh.resource_name = name
	mesh.surface_set_material(0, load(DIR + name + "_mat.tres"))
	ResourceSaver.save(mesh, DIR + name + "_mesh.tres")
	print("SAVED %s_mesh.tres aabb %s" % [name, mesh.get_aabb()])
