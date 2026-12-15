extends SceneTree
## Hits the inn with three stones head-on and photographs the wreck.
## Run: godot --path . --script res://tools/test_damage.gd -- out.png
func _initialize() -> void:
	var out := OS.get_cmdline_user_args()[0]
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 20:
		await process_frame
	var inn: Node3D = scene.find_child("inn_1", true, false)
	var dir := Vector3(0, -0.6, -1).normalized()   # coming in from the south, falling
	for k in 3:
		var p := inn.global_position + Vector3(-3.0 + 3.0 * k, 3.5, 6.0)
		inn.impact(p, dir * 55.0, 0.5 * 120.0 * 55.0 * 55.0, 120.0)
		await create_timer(0.4).timeout
	print("TEST inn destroyed %d%%" % int(100.0 * inn.fraction_destroyed()))
	await create_timer(4.0).timeout
	var cam := Camera3D.new()
	scene.add_child(cam)
	cam.current = true
	cam.look_at_from_position(inn.global_position + Vector3(10, 9, 24), inn.global_position + Vector3(0, 3, 0), Vector3.UP)
	for i in 10:
		await process_frame
	root.get_texture().get_image().save_png(out)
	print("TEST fps ", Engine.get_frames_per_second())
	quit()
