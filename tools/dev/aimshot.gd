extends SceneTree
## The aiming preview as the player sees it: from the player's eye after nudging the aim (OUT_eye.png)
## and through the spyglass at the impact (OUT_glass.png).   args: OUT_PREFIX
func _initialize() -> void:
	var out := OS.get_cmdline_user_args()[0]
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 60:
		await process_frame
	var t: Node3D = scene.find_child("Trebuchet", true, false)
	var p: Node3D = scene.find_child("Player", true, false)
	var cam: Camera3D = p.find_child("*", true, false) if false else p.get("cam")
	for c in scene.find_children("*", "CanvasLayer", true, false):
		c.visible = false
	t.load_stone(120.0)
	t.rotate_y(deg_to_rad(1.0))
	for i in 25:
		await process_frame
	var prev: Node3D = t.find_child("TrajectoryPreview", false, false)
	p.set_physics_process(false)      # hold the camera still (the player script eases fov back)
	print("PREVIEW visible=", prev.visible, " in_tree=", prev.is_visible_in_tree(), " pts=", prev._points.size(),
			" surfaces=", prev._imesh.get_surface_count(), " alpha=", prev._mat_line.albedo_color.a,
			" ring=", prev._ring.visible, " at ", prev._ring.global_position, " show=", prev._show)
	cam.look_at(prev._points[prev._points.size() * 2 / 3], Vector3.UP)
	t.rotate_y(deg_to_rad(0.1))       # a fresh change: the preview shows for the next few seconds
	for i in 8:
		await process_frame
	root.get_texture().get_image().save_png(out + "_eye.png")
	t.rotate_y(deg_to_rad(0.1))       # keep it on screen
	cam.fov = 12.0
	cam.global_position += cam.global_transform.basis.x * 2.5 + Vector3.UP * 2.0   # clear of the brazier
	for i in 8:
		await process_frame
	cam.look_at(prev._impact, Vector3.UP)
	await process_frame
	await process_frame
	root.get_texture().get_image().save_png(out + "_glass.png")
	print("SHOT aim ", prev._impact)
	quit()
