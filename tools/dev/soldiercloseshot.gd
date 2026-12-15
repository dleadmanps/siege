extends SceneTree
## Frames of camp soldiers: a patrol filmed from the side as he walks (OUT_walk_N.png) and a guard
## from the front (OUT_guard.png).   args: OUT_PREFIX
func _initialize() -> void:
	var out := OS.get_cmdline_user_args()[0]
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 3:
		await process_frame
	var patrol: Node3D
	var guard: Node3D
	for s in scene.find_children("Soldier*", "", true, false):
		if s.get("mode") == "patrol" and patrol == null:
			patrol = s
		elif s.get("mode") == "guard" and guard == null:
			guard = s
	var cam := Camera3D.new()
	cam.fov = 50
	scene.add_child(cam)
	cam.current = true
	for c in scene.find_children("*", "CanvasLayer", true, false):
		c.visible = false
	for i in 120:
		await process_frame
	for k in 6:
		var fwd := patrol.global_transform.basis.z.normalized()
		var side := fwd.cross(Vector3.UP).normalized()
		var at := patrol.global_position + Vector3.UP * 1.0
		cam.look_at_from_position(at + side * 4.2 + fwd * 0.6 + Vector3.UP * 0.25, at, Vector3.UP)
		for c in scene.find_children("*", "CanvasLayer", true, false):
			c.visible = false
		await process_frame
		await process_frame
		root.get_texture().get_image().save_png("%s_walk_%d.png" % [out, k])
		for i in 7:
			await process_frame
	var gf := guard.global_transform.basis.z.normalized()
	var ga := guard.global_position + Vector3.UP * 1.1
	cam.look_at_from_position(ga + gf * 2.0 + Vector3.UP * 0.25 + gf.cross(Vector3.UP) * 0.6, ga, Vector3.UP)
	for i in 10:
		await process_frame
	root.get_texture().get_image().save_png("%s_guard.png" % out)
	print("SHOT soldiers")
	quit()
