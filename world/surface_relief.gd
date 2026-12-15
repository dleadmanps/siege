extends Node
## Gives every textured surface depth with parallax occlusion mapping: the height maps (Poly Haven
## displacement, see tools/fetch_textures.py) are ray-marched per pixel, so stones, planks,
## thatch, bark and ground read as raised relief instead of flat paint.
##
##  - Terrain: Terrain3D's own shader plus a parallax step per texture layer
##    (world/terrain_relief.gdshader), with a relief depth in metres for each slot.
##  - Everything else: Godot's deep parallax on each material whose texture has a height map,
##    including meshes the terrain instances (boulders, spruce trunks).
## Built at runtime by siege_game.gd, like the atmosphere, so regenerating the world keeps it.

# Terrain texture slots (tools/build_world.gd): relief depth in metres.
const TERRAIN_DEPTH := {
	# About 2.5% of each texture's tile size (uv scales in world/terrain_assets.tres).
	0: 0.11,    # leafy grass      (tile ~4.5 m)
	1: 0.4,     # dark rock cliff  (tile ~17 m)
	2: 0.09,    # riverbed pebbles (tile ~2.9 m)
	3: 0.12,    # forest floor     (tile ~4.5 m)
	4: 0.1,     # stony dirt path  (tile ~3.6 m)
	5: 0.2,     # snow field       (tile ~20 m)
	6: 0.3,     # bare crag        (tile ~12.5 m)
}

# Texture set (found in a material's albedo file name) -> [height map, parallax scale].
const SETS := {
	"rustic_stone_wall": ["res://assets/textures/wood/rustic_stone_wall_height.png", 6.0],
	"weathered_planks": ["res://assets/textures/wood/weathered_planks_height.png", 3.5],
	"raw_plank_wall": ["res://assets/textures/wood/raw_plank_wall_height.png", 3.5],
	"thatch_roof_angled": ["res://assets/textures/wood/thatch_roof_angled_height.png", 6.0],
	"pine_bark": ["res://assets/textures/wood/pine_bark_height.png", 4.5],
	"cliff_side": ["res://assets/textures/terrain/cliff_side_height.png", 5.0],
}
const STONE_NORMAL := "res://assets/textures/wood/rustic_stone_wall_normal.png"

var _done := {}


func _ready() -> void:
	if OS.has_environment("SIEGE_FLAT_TEXTURES"):
		return   # dev switch: compare against the plain textures
	_terrain()
	_materials_under(get_tree().current_scene)
	# Meshes the terrain instances aren't in the scene tree; their materials are shared resources.
	for path in ["res://assets/models/boulder.glb", "res://assets/models/spruce_real.tscn"]:
		var n: Node = (load(path) as PackedScene).instantiate()
		_materials_under(n)
		n.free()
	# Stones thrown or piled later share the trebuchet's material.
	var treb := get_tree().get_first_node_in_group("trebuchet")
	if treb and treb.get("stone_material"):
		_relief(treb.stone_material)
	print("Surface relief on %d materials" % _done.size())


func _terrain() -> void:
	var terrain := get_tree().current_scene.find_child("Terrain3D", false, false)
	if terrain == null:
		return
	var mat = terrain.material
	var depths := PackedFloat32Array()
	depths.resize(32)
	for slot in TERRAIN_DEPTH:
		depths[slot] = TERRAIN_DEPTH[slot]
	mat.projection_enabled = true   # steep slopes take the texture from the side, not smeared from above
	mat.shader_override = load("res://world/terrain_relief.gdshader")
	mat.shader_override_enabled = true
	mat.set_shader_param("parallax_depth_array", depths)
	mat.set_shader_param("parallax_max_steps", 10)
	mat.set_shader_param("parallax_distance", 35.0)


func _materials_under(root: Node) -> void:
	for mi in root.find_children("*", "MeshInstance3D", true, false):
		var m3 := mi as MeshInstance3D
		if m3.mesh == null:
			continue
		for s in m3.mesh.get_surface_count():
			var m := m3.get_active_material(s)
			if m is BaseMaterial3D:
				_relief(m)


func _relief(m: BaseMaterial3D) -> void:
	if _done.has(m) or m.albedo_texture == null:
		return
	var file := m.albedo_texture.resource_path.get_file()
	if file == "" and m.albedo_texture.resource_name != "":
		file = m.albedo_texture.resource_name
	for key in SETS:
		if file.contains(key):
			_done[m] = true
			if m.uv1_triplanar:
				# Godot can't parallax triplanar mapping; give it the stone's normal map at least.
				if not m.normal_enabled and key == "rustic_stone_wall":
					m.normal_enabled = true
					m.normal_texture = load(STONE_NORMAL)
				return
			m.heightmap_enabled = true
			m.heightmap_texture = load(SETS[key][0])
			m.heightmap_scale = SETS[key][1]
			m.heightmap_deep_parallax = true
			m.heightmap_min_layers = 8
			m.heightmap_max_layers = 32
			return
