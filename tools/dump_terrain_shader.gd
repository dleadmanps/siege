extends SceneTree
## Dumps Terrain3D's built-in terrain shader (with slope projection and displacement on) to user://terrain_builtin.gdshader;
## tools/patch_terrain_shader.py turns it into world/terrain_relief.gdshader.
func _initialize() -> void:
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	for i in 3:
		await process_frame
	var t = scene.find_child("Terrain3D", false, false)
	var m = t.material
	print("OVERRIDE_ENABLED ", m.shader_override_enabled, " ", m.shader_override)
	m.projection_enabled = true
	# Include the vertex displacement code (texture heights physically lift the ground near the
	# camera); world/surface_relief.gd's override needs it when tessellation is on.
	t.tessellation_level = maxi(t.tessellation_level, 2)
	await process_frame
	m.shader_override_enabled = true
	await process_frame
	var sh: Shader = m.shader_override
	if sh:
		var f := FileAccess.open("user://terrain_builtin.gdshader", FileAccess.WRITE)
		f.store_string(sh.code)
		print("DUMPED ", sh.code.length())
	print("PARAMS ", m.get_shader_param("blend_sharpness"))
	for p in m.get_property_list():
		if p.usage & PROPERTY_USAGE_EDITOR:
			print("PROP ", p.name, " = ", m.get(p.name))
	quit()
