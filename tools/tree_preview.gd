extends SceneTree
## Look at the spruce on its own in plain daylight: a hero shot of LOD0 and a lineup of LOD0..3.
## Run: godot --path . --script res://tools/tree_preview.gd -- out_prefix
func _initialize() -> void:
	var prefix: String = OS.get_cmdline_user_args()[0] if OS.get_cmdline_user_args().size() > 0 else "user://tree"
	var stage := Node3D.new()
	root.add_child(stage)
	current_scene = stage
	var sky_mat := ProceduralSkyMaterial.new()
	sky_mat.sky_top_color = Color(0.3, 0.48, 0.75)
	sky_mat.sky_horizon_color = Color(0.7, 0.76, 0.82)
	var sky := Sky.new()
	sky.sky_material = sky_mat
	var env := Environment.new()
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.ssao_enabled = true
	env.sdfgi_enabled = true
	var we := WorldEnvironment.new()
	we.environment = env
	stage.add_child(we)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-35, 35, 0)
	sun.light_energy = 1.4
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 120.0
	stage.add_child(sun)
	var ground := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(400, 400)
	var gm := StandardMaterial3D.new()
	gm.albedo_texture = load("res://assets/textures/terrain/forrest_ground_01_albedo_height.png")
	gm.uv1_scale = Vector3(60, 60, 1)
	pm.material = gm
	ground.mesh = pm
	stage.add_child(ground)
	var scene: PackedScene = load("res://assets/models/spruce_real.tscn")
	var cam := Camera3D.new()
	cam.fov = 55.0
	stage.add_child(cam)
	cam.current = true

	# Hero: LOD0 close up, with a couple of others behind.
	for p in [Vector3(0, 0, 0), Vector3(-9, 0, -14), Vector3(10, 0, -20), Vector3(-20, 0, -30)]:
		var t: Node3D = scene.instantiate()
		stage.add_child(t)
		t.position = p
		t.rotation.y = p.x * 0.37
		_only_lod(t, 0)
	cam.look_at_from_position(Vector3(4, 4.5, 19), Vector3(0, 6.5, 0), Vector3.UP)
	for i in 120:
		await process_frame
	root.get_texture().get_image().save_png(prefix + "_hero.png")
	cam.look_at_from_position(Vector3(1.5, 2.2, 6.5), Vector3(-0.5, 5.0, 0), Vector3.UP)
	for i in 30:
		await process_frame
	root.get_texture().get_image().save_png(prefix + "_close.png")

	# Lineup: LOD0..LOD3, left to right.
	for c in stage.get_children():
		if c.scene_file_path != "":
			c.queue_free()
	for lod in 4:
		var t: Node3D = scene.instantiate()
		stage.add_child(t)
		t.position = Vector3((lod - 1.5) * 11.0, 0, 0)
		_only_lod(t, lod)
	cam.look_at_from_position(Vector3(0, 7, 40), Vector3(0, 7, 0), Vector3.UP)
	for i in 60:
		await process_frame
	root.get_texture().get_image().save_png(prefix + "_lods.png")
	print("PREVIEW ", prefix)
	quit()


func _only_lod(t: Node3D, lod: int) -> void:
	for c in t.get_children():
		c.visible = c.name.ends_with("LOD%d" % lod)
