extends SceneTree
## Headless playtest: loads a stone, lowers the arm, fires, and reports the shot.
## Run: godot --headless --path . --script res://tools/test_siege.gd -- [counterweight_kg] [prong_deg] [stone_kg] [aim_deg]

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var cwkg := float(args[0]) if args.size() > 0 else 16000.0
	var prong := float(args[1]) if args.size() > 1 else 38.0
	var kg := float(args[2]) if args.size() > 2 else 120.0
	var aim := float(args[3]) if args.size() > 3 else 0.0
	var scene: Node = (load("res://main.tscn") as PackedScene).instantiate()
	root.add_child(scene)
	current_scene = scene
	for i in 30:
		await process_frame
	var t: Node3D = scene.find_child("Trebuchet", true, false)
	var p: Node3D = scene.find_child("Player", true, false)
	var game: Node = scene.find_child("SiegeGame", true, false)
	var log := []
	t.message.connect(func(m): log.append(m))
	print("TEST buildings=%d chunks=%d" % [game.buildings.size(), game.buildings.reduce(func(a, b): return a + b.chunks.size(), 0)])
	t.counterweight = cwkg
	t.prong_deg = prong
	t.rotate_y(deg_to_rad(aim))
	print("TEST pile prompt at rest: ", t.pile_prompt(kg))
	t.load_stone(kg)
	t.interact("winch", "E", 0.0, p)
	var t0 := Time.get_ticks_msec()
	while t.arm_state != t.Arm.COCKED and Time.get_ticks_msec() - t0 < 10000:
		await process_frame
	print("TEST lowered in %.1f s, state=%s" % [(Time.get_ticks_msec() - t0) / 1000.0, t.arm_text()])
	print("TEST before firing: ", t.arm_text(), " | ", t.next_step())
	p.global_position = t.to_global(t.PEG + Vector3(0.5, 0.5, 0.5))
	var fired: Array = []
	t.fired.connect(func(s): fired.append(s))
	t.interact("peg", "E", 0.0, p)
	var landed := Vector3.ZERO
	var peak := 0.0
	for i in 60 * 22:
		await physics_frame
		if fired.size() > 0 and is_instance_valid(fired[0]):
			var s: RigidBody3D = fired[0]
			if peak == 0.0:
				print("TEST camera following stone: ", game.follow == s and game.follow_cam.current)
			peak = maxf(peak, s.global_position.y)
			if s.get_meta("reported", false) and landed == Vector3.ZERO:
				landed = s.global_position
	var from := t.global_position
	if fired.is_empty():
		print("TEST no stone left the sling")
	else:
		print("TEST release: ", t.release)
		print("TEST landed %.0f m out (peak %.0f m), at %s" % [Vector2(landed.x - from.x, landed.z - from.z).length(), peak - from.y, landed])
	var lost := 0.0
	for b in game.buildings:
		if b.lost_mass > 0.0:
			print("TEST damaged %s: %d%%" % [b.name, int(100.0 * b.fraction_destroyed())])
		lost += b.lost_mass
	print("TEST HUD: ", game.lbl_damage.text.replace("\n", " | "))
	print("TEST msg: ", game.lbl_msg.text)
	print("TEST state after: ", t.arm_text(), " shots=", t.shots)
	print("TEST log: ", log)
	if args.size() > 4:
		# Look at the wreck: the inn from 30 m off, then the whole shot from the camp.
		var inn: Node3D = scene.find_child("inn_1", true, false)
		var cam := Camera3D.new()
		scene.add_child(cam)
		cam.current = true
		cam.look_at_from_position(inn.global_position + Vector3(-26, 14, 26), inn.global_position + Vector3(0, 3, 0), Vector3.UP)
		for i in 20:
			await process_frame
		root.get_texture().get_image().save_png(args[4])
		print("TEST shot ", args[4])
	quit()
