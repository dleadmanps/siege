extends SceneTree
func _initialize() -> void:
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 240:
		await process_frame
	var samples := []
	for i in 8:
		await create_timer(0.5).timeout
		samples.append(Engine.get_frames_per_second())
	print("FPS ", samples)
	quit()
