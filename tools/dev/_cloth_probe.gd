extends SceneTree
func _initialize() -> void:
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 120:
		await process_frame
	var cl := scene.find_child("Cloth", false, false)
	print("CLOTHS ", cl.cloths.size())
	for s in 20:
		await create_timer(1.0).timeout
		var mx := 0.0
		var act := 0
		var bad := 0
		for c in cl.cloths:
			if c.active:
				act += 1
				for k in c.pos.size():
					if not c.pos[k].is_finite(): bad += 1
					else: mx = maxf(mx, c.pos[k].distance_to(c.xf * c.rest[k]))
		print("t=%d active=%d maxdev=%.2f bad=%d fps=%d" % [s, act, mx, bad, Engine.get_frames_per_second()])
	quit()
