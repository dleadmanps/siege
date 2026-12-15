extends SceneTree
## Opens main.tscn, lets it settle, saves a screenshot and quits.
## Run: godot --path . --script res://tools/screenshot.gd -- out.png [x y z  tx ty tz]
func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var out := args[0] if args.size() > 0 else "user://shot.png"
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	if args.size() >= 7:
		var cam := Camera3D.new()
		scene.add_child(cam)
		cam.current = true
		var eye := Vector3(float(args[1]), float(args[2]), float(args[3]))
		cam.look_at_from_position(eye, Vector3(float(args[4]), float(args[5]), float(args[6])), Vector3.UP)
	for i in 150:
		await process_frame
	root.get_texture().get_image().save_png(out)
	print("SHOT ", out)
	quit()
